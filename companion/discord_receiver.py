"""Discord voice receiver — captures, decrypts, and decodes incoming voice audio.

Registers a raw-socket listener on the VoiceClient's UDP connection to intercept
encrypted voice packets.  Each packet is NaCl-decrypted (using the secret key from
the voice server handshake), Opus-decoded to 16-bit mono PCM, and fed through the
same energy-based VAD used by ``AudioCapture``.  Complete utterances are dispatched
via an ``on_utterance`` callback with the same PCM-bytes signature.

Thread-safety: the socket-listener callback fires on the ``SocketReader`` thread.
Raw PCM chunks are pushed through a thread-safe queue and processed on the event loop.
"""

from __future__ import annotations

import asyncio
import audioop
import logging
import struct
import sys
import time
from typing import Callable, Optional

import discord
import nacl.secret
import nacl.utils

logger = logging.getLogger(__name__)

try:
    import audioop as _audioop_mod
except ImportError:
    import audioop_lts as _audioop_mod


SAMPLE_RATE: int = 48000
CHUNK_SIZE: int = 960
SILENCE_THRESHOLD: int = 500
SILENCE_DURATION: float = 1.2
MAX_UTTERANCE_DURATION: float = 30.0
FRAMES_PER_CHUNK_S: float = CHUNK_SIZE / SAMPLE_RATE

OPUS_FRAME_SIZE: int = SAMPLE_RATE * 20 // 1000
OPUS_MAX_PACKET: int = 4000



class DiscordReceiverError(Exception):
    """Raised when the Discord voice receiver cannot be initialised."""



class DiscordVoiceReceiver:
    """Captures Discord voice audio from the UDP socket, decrypts, decodes, VAD.

    Parameters
    ----------
    voice_client:
        An active ``discord.VoiceClient`` that is already connected to a
        voice channel.  Its ``secret_key`` and ``mode`` are used for
        decryption.

    Keyword Args:
        silence_threshold: RMS energy below which audio is silence.
        silence_duration: Seconds of sustained silence to end an utterance.
    """

    def __init__(
        self,
        voice_client: discord.VoiceClient,
        *,
        silence_threshold: int = SILENCE_THRESHOLD,
        silence_duration: float = SILENCE_DURATION,
    ) -> None:
        self._voice_client = voice_client
        self._silence_threshold = silence_threshold
        self._silence_duration = silence_duration

        self._callback: Optional[Callable[[bytes], None]] = None
        self._running = False

        self._buffers: dict[int, bytearray] = {}
        self._last_speech: dict[int, float] = {}
        self._speaking: dict[int, bool] = {}

        self._decoders: dict[int, object] = {}

        self._dave_session = getattr(voice_client._connection, 'dave_session', None)
        self._ssrc_to_user: dict[int, int] = {}

        self._pcm_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._process_task: Optional[asyncio.Task[None]] = None


    def set_on_utterance(self, callback: Callable[[bytes], None]) -> None:
        """Register the callback invoked when a complete utterance is detected."""
        self._callback = callback

    async def start_capture(self) -> None:
        """Register the socket listener and begin processing."""
        if self._running:
            return

        vc = self._voice_client
        conn_state = vc._connection

        mode = vc.mode
        if mode not in _SUPPORTED_MODES:
            raise DiscordReceiverError(
                f"Unsupported encryption mode: {mode}. "
                f"Supported: {list(_SUPPORTED_MODES.keys())}"
            )

        secret = bytes(vc.secret_key)
        if len(secret) != 32:
            raise DiscordReceiverError(
                f"Invalid secret key length: {len(secret)} (expected 32)"
            )

        self._mode = mode
        self._secret_key = secret

        conn_state.add_socket_listener(self._on_raw_packet)
        self._running = True

        conn_state._socket_reader.resume(force=True)

        dave_active = conn_state.can_encrypt
        dave_version = conn_state.dave_protocol_version
        logger.info(
            "DAVE E2EE state: active=%s version=%s",
            dave_active, dave_version,
        )

        self._process_task = asyncio.create_task(self._process_pcm_loop())

        logger.info(
            "DiscordVoiceReceiver started (mode=%s, ssrc=%s, socket=%s)",
            mode, vc.ssrc,
            "connected" if conn_state.is_connected() else "NOT connected",
        )

    async def stop_capture(self) -> None:
        """Unregister the socket listener and stop processing."""
        self._running = False

        if self._voice_client and self._voice_client._connection:
            try:
                self._voice_client._connection.remove_socket_listener(
                    self._on_raw_packet
                )
            except Exception:
                pass

        if self._process_task is not None:
            self._process_task.cancel()
            try:
                await self._process_task
            except asyncio.CancelledError:
                pass
            self._process_task = None

        self._cleanup_decoders()
        self._buffers.clear()
        self._last_speech.clear()
        self._speaking.clear()

        logger.info("DiscordVoiceReceiver stopped")


    def _on_raw_packet(self, data: bytes) -> None:
        """Socket-listener callback — decrypt, decode, queue (SocketReader thread)."""
        if not hasattr(self, '_cb_called'):
            self._cb_called = True
            logger.info("CALLBACK FIRED! First raw packet: %d bytes", len(data))

        if not self._running or len(data) < 12:
            return

        try:
            header = data[:12]
            payload_type = header[1] & 0x7F

            if not hasattr(self, '_pkt_seen'):
                self._pkt_seen = 0
            self._pkt_seen += 1
            if self._pkt_seen <= 5:
                ssrc_raw = struct.unpack_from(">I", header, 8)[0]
                logger.info(
                    "Packet #%d: len=%d type=%d(0x%x) ssrc=%d mode=%s",
                    self._pkt_seen, len(data), payload_type, payload_type,
                    ssrc_raw, getattr(self, '_mode', '?'),
                )

            if payload_type != 0x78:
                return

            ssrc = struct.unpack_from(">I", header, 8)[0]

            if ssrc == self._voice_client.ssrc:
                return

            encrypted = data[12:]

            nacl_decrypted = self._decrypt_packet(header, encrypted)
            if nacl_decrypted is None:
                if not hasattr(self, '_decrypt_fails'):
                    self._decrypt_fails = 0
                self._decrypt_fails += 1
                if self._decrypt_fails <= 3:
                    logger.warning("NaCl decrypt failed (ssrc=%d, len=%d)", ssrc, len(encrypted))
                return
            if len(nacl_decrypted) < 2:
                return

            if self._dave_session is not None and self._dave_session.ready:
                user_id = self._ssrc_to_user.get(ssrc)
                if user_id is not None:
                    try:
                        opus_frame = self._dave_session.decrypt(
                            user_id, "audio", nacl_decrypted
                        )
                    except Exception:
                        self._ssrc_to_user.pop(ssrc, None)
                        opus_frame = None
                else:
                    opus_frame = None

                if opus_frame is None:
                    opus_frame = self._dave_discover_ssrc(ssrc, nacl_decrypted)
                    if opus_frame is None:
                        return
            else:
                opus_frame = nacl_decrypted

            if not hasattr(self, '_first_decrypt_ok'):
                self._first_decrypt_ok = True
                dave_str = "+DAVE" if self._dave_session and self._dave_session.ready else ""
                logger.info("First successful decryption%s! opus_frame=%d bytes", dave_str, len(opus_frame))

            pcm_bytes = self._decode_opus(ssrc, opus_frame)
            if pcm_bytes is None:
                if not hasattr(self, '_decode_fails'):
                    self._decode_fails = 0
                self._decode_fails += 1
                if self._decode_fails <= 3:
                    logger.warning("Opus decode failed (ssrc=%d, frame=%d bytes)", ssrc, len(opus_frame))
                return
            if len(pcm_bytes) < 4:
                return

            loop = self._voice_client.loop
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(self._pcm_queue.put_nowait, pcm_bytes)

            if not hasattr(self, '_pkt_count'):
                self._pkt_count = 0
            self._pkt_count += 1
            if self._pkt_count % 200 == 1:
                logger.info("Received %d voice packets so far", self._pkt_count)

        except Exception as exc:
            if not hasattr(self, '_err_count'):
                self._err_count = 0
            self._err_count += 1
            if self._err_count <= 3:
                logger.warning("Packet processing error #%d: %s", self._err_count, exc)


    async def _process_pcm_loop(self) -> None:
        """Consume PCM chunks from the queue and run VAD."""
        chunk_count = 0
        speech_count = 0
        logger.info("PCM processor started, waiting for voice packets...")

        while self._running:
            try:
                pcm = await asyncio.wait_for(self._pcm_queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue

            chunk_count += 1
            if chunk_count % 50 == 1:
                logger.debug("Received %d PCM chunks so far (%d with speech)",
                             chunk_count, speech_count)

            now = time.monotonic()
            rms = _audioop_mod.rms(pcm, 2) if len(pcm) >= 2 else 0

            ssrc = 0
            buf = self._buffers.get(ssrc)
            if buf is None:
                buf = bytearray()
                self._buffers[ssrc] = buf

            if rms > self._silence_threshold:
                buf.extend(pcm)
                self._last_speech[ssrc] = now
                self._speaking[ssrc] = True
                speech_count += 1
            elif self._speaking.get(ssrc, False):
                buf.extend(pcm)
                silence_gap = now - self._last_speech.get(ssrc, now)
                utterance_dur = len(buf) / (SAMPLE_RATE * 2)

                if silence_gap >= self._silence_duration and utterance_dur >= 0.3:
                    utterance = bytes(buf)
                    self._buffers[ssrc] = bytearray()
                    self._speaking[ssrc] = False

                    logger.info("Utterance detected: %.2fs, %d bytes (rms=%d)",
                                utterance_dur, len(utterance), rms)

                    cb = self._callback
                    if cb is not None:
                        mono_16k = _resample_48k_to_16k(utterance)
                        if len(mono_16k) > 0:
                            cb(mono_16k)

                elif utterance_dur >= MAX_UTTERANCE_DURATION:
                    utterance = bytes(buf)
                    self._buffers[ssrc] = bytearray()
                    self._speaking[ssrc] = False

                    cb = self._callback
                    if cb is not None:
                        mono_16k = _resample_48k_to_16k(utterance)
                        if len(mono_16k) > 0:
                            cb(mono_16k)


    def _dave_discover_ssrc(self, ssrc: int, dave_packet: bytes) -> Optional[bytes]:
        """Try to decrypt *dave_packet* with every known user_id.

        On success the (ssrc → user_id) mapping is cached and the raw Opus
        bytes are returned.  On failure ``None`` is returned.
        """
        if self._dave_session is None:
            return None

        user_ids = self._dave_session.get_user_ids()
        for uid in user_ids:
            try:
                result = self._dave_session.decrypt(uid, "audio", dave_packet)
                if result is not None and len(result) > 0:
                    self._ssrc_to_user[ssrc] = uid
                    logger.info("Mapped SSRC %d → user_id %d (DAVE decrypt OK)", ssrc, uid)
                    return result
            except Exception:
                continue

        return None

    def _decrypt_packet(self, header: bytes, encrypted: bytes) -> Optional[bytes]:
        """NaCl-decrypt the UDP payload based on ``self._mode``."""
        mode = self._mode
        key = self._secret_key

        if mode == "aead_xchacha20_poly1305_rtpsize":
            return self._decrypt_aead(header, encrypted, key)
        elif mode == "xsalsa20_poly1305":
            return self._decrypt_xsalsa20(header, encrypted, key)
        elif mode == "xsalsa20_poly1305_suffix":
            return self._decrypt_xsalsa20_suffix(header, encrypted, key)
        elif mode == "xsalsa20_poly1305_lite":
            return self._decrypt_xsalsa20_lite(header, encrypted, key)
        return None

    @staticmethod
    def _decrypt_aead(
        header: bytes, encrypted: bytes, key: bytes
    ) -> Optional[bytes]:
        """AEAD XChaCha20-Poly1305 (with RTP header as AAD)."""
        if len(encrypted) < 4:
            return None
        try:
            nonce = bytearray(24)
            nonce[:4] = encrypted[-4:]
            ciphertext = encrypted[:-4]
            box = nacl.secret.Aead(key)
            return box.decrypt(bytes(ciphertext), bytes(header), bytes(nonce))
        except Exception:
            return None

    @staticmethod
    def _decrypt_xsalsa20(
        header: bytes, encrypted: bytes, key: bytes
    ) -> Optional[bytes]:
        """XSalsa20-Poly1305 (nonce = header padded to 24 bytes)."""
        try:
            nonce = bytearray(24)
            nonce[:12] = header
            box = nacl.secret.SecretBox(key)
            return box.decrypt(bytes(encrypted), bytes(nonce))
        except Exception:
            return None

    @staticmethod
    def _decrypt_xsalsa20_suffix(
        header: bytes, encrypted: bytes, key: bytes
    ) -> Optional[bytes]:
        """XSalsa20-Poly1305 Suffix (nonce = last 24 bytes)."""
        if len(encrypted) < 24:
            return None
        try:
            nonce = encrypted[-24:]
            ciphertext = encrypted[:-24]
            box = nacl.secret.SecretBox(key)
            return box.decrypt(bytes(ciphertext), bytes(nonce))
        except Exception:
            return None

    @staticmethod
    def _decrypt_xsalsa20_lite(
        header: bytes, encrypted: bytes, key: bytes
    ) -> Optional[bytes]:
        """XSalsa20-Poly1305 Lite (nonce prefix = last 4 bytes)."""
        if len(encrypted) < 4:
            return None
        try:
            nonce = bytearray(24)
            nonce[:4] = encrypted[-4:]
            ciphertext = encrypted[:-4]
            box = nacl.secret.SecretBox(key)
            return box.decrypt(bytes(ciphertext), bytes(nonce))
        except Exception:
            return None


    def _decode_opus(self, ssrc: int, opus_frame: bytes) -> Optional[bytes]:
        """Decode a single Opus frame → 16-bit mono PCM bytes (48 kHz)."""
        try:
            import discord.opus
            from discord.opus import _lib as opus_lib
            import ctypes

            if ssrc not in self._decoders:
                error = ctypes.c_int()
                dec = opus_lib.opus_decoder_create(48000, 1, ctypes.byref(error))
                if error.value != 0:
                    logger.warning(
                        "opus_decoder_create failed: %d", error.value
                    )
                    return None
                self._decoders[ssrc] = dec

            decoder = self._decoders[ssrc]
            pcm_buf = (ctypes.c_short * (OPUS_FRAME_SIZE))()
            samples = opus_lib.opus_decode(
                decoder,
                opus_frame,
                len(opus_frame),
                pcm_buf,
                OPUS_FRAME_SIZE,
                0,
            )
            if samples < 0:
                return None

            return bytes(pcm_buf[:samples * 2])
        except Exception:
            return None

    def _cleanup_decoders(self) -> None:
        """Destroy all Opus decoder handles."""
        try:
            from discord.opus import _lib as opus_lib
            for dec in self._decoders.values():
                opus_lib.opus_decoder_destroy(dec)
        except Exception:
            pass
        self._decoders.clear()



_SUPPORTED_MODES: dict[str, bool] = {
    "aead_xchacha20_poly1305_rtpsize": True,
    "xsalsa20_poly1305": True,
    "xsalsa20_poly1305_suffix": True,
    "xsalsa20_poly1305_lite": True,
}



def _resample_48k_to_16k(pcm_48k: bytes) -> bytes:
    """Average every 3 samples to downsample 48kHz 16-bit mono → 16kHz."""
    if len(pcm_48k) < 6:
        return b""
    samples = struct.unpack(f"<{len(pcm_48k)//2}h", pcm_48k)
    out = []
    for i in range(0, len(samples) - 2, 3):
        avg = (samples[i] + samples[i + 1] + samples[i + 2]) // 3
        out.append(avg)
    return struct.pack(f"<{len(out)}h", *out)
