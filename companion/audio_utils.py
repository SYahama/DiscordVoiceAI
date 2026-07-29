"""
Audio processing utilities for the Voice AI Companion.

Provides pure-Python (stdlib-only) helpers for PCM energy calculation,
WAV serialization, header generation, and silence trimming.
"""

import io
import math
import struct
import wave


def calculate_energy(pcm_chunk: bytes) -> float:
    """Compute the RMS energy of a 16-bit signed mono PCM chunk.

    Args:
        pcm_chunk: Raw 16-bit signed little-endian PCM byte data.

    Returns:
        RMS energy as a float. Returns 0.0 for an empty or
        unaligned chunk.
    """
    if not pcm_chunk:
        return 0.0

    sample_count = len(pcm_chunk) // 2
    if sample_count == 0:
        return 0.0

    fmt = f"<{sample_count}h"
    try:
        samples = struct.unpack(fmt, pcm_chunk[: sample_count * 2])
    except struct.error:
        return 0.0

    if not samples:
        return 0.0

    sum_sq = sum(sample * sample for sample in samples)
    rms = math.sqrt(sum_sq / len(samples))
    return rms


def create_wav_header(
    data_size: int,
    sample_rate: int = 16000,
    sample_width: int = 2,
    channels: int = 1,
) -> bytes:
    """Generate a WAV header (44 bytes) for the given audio parameters.

    Args:
        data_size: Size of the PCM data in bytes.
        sample_rate: Sample rate in Hz (default 16000).
        sample_width: Bytes per sample (default 2 for 16-bit).
        channels: Number of audio channels (default 1 for mono).

    Returns:
        44-byte WAV RIFF header as bytes.
    """
    block_align = channels * sample_width
    byte_rate = sample_rate * block_align

    header = struct.pack(
        "<4sI4s4sIHHIIHH",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        sample_width * 8,
    )

    header += struct.pack(
        "<4sI",
        b"data",
        data_size,
    )

    return header


def pcm_to_wav_bytes(
    pcm_data: bytes,
    sample_rate: int = 16000,
    sample_width: int = 2,
    channels: int = 1,
) -> bytes:
    """Wrap raw PCM audio data in a valid WAV container (in-memory).

    Args:
        pcm_data: Raw PCM byte data.
        sample_rate: Sample rate in Hz (default 16000).
        sample_width: Bytes per sample (default 2 for 16-bit).
        channels: Number of audio channels (default 1 for mono).

    Returns:
        Complete WAV file content as bytes.
    """
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_data)
    return buf.getvalue()


def trim_silence(
    pcm_data: bytes,
    threshold: float,
    chunk_size: int = 1024,
) -> bytes:
    """Remove leading and trailing silence from PCM audio data.

    Silence is determined by comparing each chunk's RMS energy against
    the supplied *threshold*. A chunk is considered silent when its
    energy is below the threshold.

    Args:
        pcm_data: Raw 16-bit signed mono PCM byte data.
        threshold: RMS energy threshold below which audio is considered
            silence. Typical values range from 0.0 to a few hundred,
            depending on input volume.
        chunk_size: Number of bytes per chunk (default 1024). Must be
            a multiple of 2 (the sample width for 16-bit audio).

    Returns:
        Trimmed PCM byte data with leading and trailing silence removed.
        Returns an empty bytes object if the entire input is silence.
    """
    data = pcm_data
    chunk_size = max(2, chunk_size - (chunk_size % 2))

    if not data or len(data) < chunk_size:
        return data

    start = 0
    while start < len(data):
        chunk = data[start : start + chunk_size]
        if calculate_energy(chunk) >= threshold:
            break
        start += chunk_size

    if start >= len(data):
        return b""

    end = len(data)
    while end > start:
        chunk_start = max(end - chunk_size, 0)
        chunk = data[chunk_start:end]
        if calculate_energy(chunk) >= threshold:
            break
        end = chunk_start

    return data[start:end]
