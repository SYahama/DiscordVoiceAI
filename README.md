# Voice AI Companion

> **A Discord bot that reads your text messages and speaks them out loud in a voice channel using AI.**
>
> You type. ChatGPT or DeepSeek AI thinks. The bot speaks the answer in voice chat. That's it. No microphone needed. No complicated setup. Just text in, voice out.

---

## Switching Between ChatGPT and DeepSeek

The bot works with both. To switch, open `config.json` and change **two lines:**

**Use DeepSeek (default, cheaper):**
```json
"api_provider": "deepseek",
"ai_api_key": "sk-your-deepseek-key-here"
```

**Use ChatGPT / OpenAI:**
```json
"api_provider": "openai",
"ai_api_key": "sk-your-openai-key-here"
```

That's it. The model and API URL are auto-detected — `gpt-4o` for OpenAI, `deepseek-chat` for DeepSeek. To override the model, add `"ai_model": "gpt-3.5-turbo"` (or any model name). Restart the bot after changing.

---

## Wait, What Even Is This? (For People Who've Never Coded)

Imagine you're in a Discord voice channel with your friends. Normally, someone types a message in the text chat and everyone reads it. This bot changes that: when you type a message, the bot **reads your message, sends it to an AI brain (DeepSeek), gets a response, and speaks that response out loud** into the voice channel so everyone can hear it.

It's like having a smart friend sitting in the voice call who reads the text chat and responds verbally. Except the friend is an AI.

Here's the step-by-step of what happens when you type "hey what's the weather like":

1. You type `hey what's the weather like` in any Discord text channel
2. The bot sees your message
3. The bot sends your text to DeepSeek (an AI, similar to ChatGPT)
4. DeepSeek thinks for a second and responds with something like "I can't check the weather directly, but it feels pretty nice outside! You should go take a look."
5. The bot converts that text response into an audio file (like an MP3) using Google's text-to-speech technology
6. The bot plays that audio file into the Discord voice channel
7. Everyone in the voice channel hears the AI's response

All of this happens in about 2-5 seconds. You type, you hear a response. That's the whole thing.

### The Cool Part: Anyone Can Talk to It

It's not just you. Anyone in your Discord server can type a message, and the bot will respond. Your friends can ask it questions, tell it jokes, ask it to make beatboxing sounds — whatever. The bot responds to everyone equally.

### Slash Commands? What Are Those?

When you type `/` in Discord, you see a menu of commands pop up. Those are slash commands — Discord's built-in way to tell bots what to do. This bot adds these slash commands to your server:

| Command | What it does (in plain English) |
|---------|-------------------------------|
| `/join` | The bot enters your voice channel. You must be in a voice channel first for this to work. |
| `/leave` | The bot leaves the voice channel. |
| `/listen` | Tells the bot "start paying attention to what people type." Without this, the bot ignores messages. |
| `/stop` | Tells the bot "stop paying attention for now." It stays in the voice channel but stops responding. |
| `/say hello everyone` | Makes the bot speak the exact words you typed. No AI involved — just reads your text aloud. |
| `/ask what is the meaning of life` | Sends your question to the DeepSeek AI and speaks the answer in the voice channel. |

All of the bot's text responses to you (like "Joined the voice channel!" or "Conversation started!") are **ephemeral** — that means only you can see them. They don't clutter up the chat for everyone else.

---

## A Glossary: Words You'll See in This Document

Before we dive deeper, here's what all those technical acronyms mean in normal human language:

| Term | What It Actually Means |
|------|----------------------|
| **Bot** | A program that runs 24/7 and automatically does things on Discord. Not a real person — just code. |
| **API** (Application Programming Interface) | A way for two programs to talk to each other over the internet. Think of it like a waiter: you tell the waiter what you want, the waiter tells the kitchen, the kitchen makes it, the waiter brings it back. The API is the waiter. |
| **API Key** | A secret password that proves you're allowed to use an API. Like a keycard that lets you into a building. |
| **Token** (Discord Bot Token) | The secret password that lets your bot log into Discord. NEVER share this with anyone — it's like your password. |
| **LLM** (Large Language Model) | The "AI brain." A massive computer program trained on billions of texts that can understand and generate human language. ChatGPT, DeepSeek, and Claude are all LLMs. |
| **TTS** (Text-to-Speech) | Turning written words into spoken audio. You give it text ("hello world"), it gives you an audio file of someone saying "hello world." |
| **STT** (Speech-to-Text) | The opposite of TTS. Turning spoken audio into written words. Your phone's voice typing uses this. |
| **PCM** (Pulse Code Modulation) | The raw digital form of sound. Like a .wav file — just numbers representing sound waves. |
| **Opus** | A special format for compressing voice audio. Discord uses Opus to make voice chat use less internet bandwidth. |
| **FFmpeg** | A powerful tool that converts audio/video between different formats. The bot uses it to play MP3 files into Discord. |
| **VAD** (Voice Activity Detection) | Figuring out whether someone is speaking or silent. Like the green ring that lights up around your avatar in Discord when you talk. |
| **NaCl** (pronounced "salt") | An encryption library. It scrambles data so only the intended recipient can read it. Discord uses it to keep voice calls private. |
| **DAVE** (Discord Audio Video Encryption) | Discord's newer, stronger encryption for voice calls. Think of it as NaCl but with extra locks. |
| **SSRC** (Synchronization Source) | A number that identifies who is speaking in a voice call. Everyone in the call gets their own SSRC number. |
| **UDP** (User Datagram Protocol) | A way to send data over the internet that prioritizes speed over reliability. Voice calls use UDP because a tiny glitch is better than a delay. |
| **WebSocket** | A persistent connection between two programs. Unlike regular web browsing (ask → answer → disconnect), a WebSocket stays open for continuous back-and-forth. |
| **Guild** | Discord's internal name for a "server." When the code says `guild`, it means your Discord server. |
| **Package / Library / Dependency** | Pre-written code that someone else made, which you can use in your project. Saves you from reinventing the wheel. |

---

## How It Was Built: The Complete Story

This section tells the entire story of how this bot was created — the original vision, every roadblock, every breakthrough, and why certain decisions were made. It's written so that even if you've never written a line of code, you can follow along.

### Chapter 1: The Original Dream (Voice-to-Voice)

The project started with an ambitious idea: build a Discord bot that could have a **real voice conversation.** Not just read text aloud — actually listen to people speaking in a voice channel, understand what they're saying, think of a response, and speak back. A full conversation loop, like talking to another person.

This meant the bot needed to do five things in sequence, over and over:

1. **Hear audio** from the Discord voice channel (capture the voices of people speaking)
2. **Convert speech to text** (transcribe what was said)
3. **Send the text to an AI** (get a smart response)
4. **Convert that AI text back to speech** (generate an audio file of the response)
5. **Play the audio** into the voice channel (so everyone hears it)

Then loop back to step 1 and wait for the next person to speak. Simple in concept, incredibly difficult in practice.

### Chapter 2: The First Roadblock — discord.py Can't Receive Voice

Every Discord bot uses a library (pre-written code) called `discord.py` to talk to Discord's servers. This library handles all the complicated stuff: connecting to Discord, sending messages, joining voice channels, playing audio.

Here's the thing: `discord.py` is great at **sending** audio into a voice channel (playing music, sound effects, TTS). But it has **no way to receive** audio from a voice channel. There's no function called `get_audio()` or `listen()` that gives you the raw sound of people talking.

Why doesn't it have this? Because most Discord bots don't need to listen. Music bots just play songs. Soundboard bots just play clips. Voice receiving is an extremely niche feature — so niche that the library's developers never built it.

The missing feature is called "voice receiving" or "audio sink" support. It was planned for discord.py 2.0 but was never finished. The version installed on this project (2.8.0 alpha) still doesn't have it.

**What we tried first:** Fork discord.py (make our own copy) and add voice receiving ourselves. This was immediately abandoned — maintaining a custom version of a massive library is a nightmare. Every time the real discord.py updates, you have to merge those changes into your fork. Not practical.

### Chapter 3: The Packet Interception Approach

Since we couldn't use discord.py's API to receive audio, we went one level deeper: **intercept the raw internet traffic.**

Here's how Discord voice calls actually work under the hood:

When you speak in a Discord voice channel, your computer:
1. Records your voice through your microphone
2. Compresses the audio using Opus (to save bandwidth)
3. Encrypts it using NaCl (so nobody can eavesdrop)
4. Wraps it in an RTP packet (a standard format for real-time audio)
5. Sends it over UDP (a fast internet protocol) to Discord's servers
6. Discord's servers relay that packet to everyone else in the call
7. Everyone else's computer decrypts, decompresses, and plays the audio

The bot's computer receives those same encrypted UDP packets. They arrive at the bot's network socket (think of a socket as a mailbox where internet packets get delivered). discord.py internally reads those packets and — normally — ignores them because there's no receive API.

But discord.py does expose a low-level hook: `add_socket_listener()`. This lets you register a function that gets called every time a raw UDP packet arrives at the voice socket. It's not documented, it's not intended for public use, but it exists.

**The `discord_receiver.py` module was born.** It registers a socket listener. For every raw packet that arrives, it:

1. Reads the first 12 bytes (the RTP header) to find out who is speaking (the SSRC number)
2. Skips packets that came from the bot itself (otherwise the bot would hear its own TTS output and create an echo loop)
3. Uses the secret encryption key (obtained during the voice connection handshake) to NaCl-decrypt the packet payload
4. Feeds the decrypted data — which should be Opus-compressed audio — through an Opus decoder (using discord.py's built-in libopus bindings)
5. Gets raw PCM audio (48,000 numbers per second representing the sound wave)
6. Converts from 48kHz to 16kHz (downsampling, because speech recognition works better at 16kHz)
7. Runs the samples through a Voice Activity Detector (energy-based: if the sound is loud enough, it's speech; if it's quiet, it's silence)
8. When enough silence follows speech, the accumulated audio segment is considered a "complete utterance" and gets dispatched to the speech recognition pipeline

This worked. Packets arrived. Decryption succeeded. Opus decoding produced real audio. VAD detected utterances. It was beautiful.

### Chapter 4: The SocketReader Pause Bug

Then we hit a subtle bug. discord.py's internal `SocketReader` thread (the thing that reads from the UDP socket and calls our listener) has a pause/resume mechanism. When nobody is speaking, it pauses to save CPU. When someone starts speaking, it resumes.

The problem: if the reader is paused when we register our listener, it **stays paused.** There's a flag called `_idle_paused` that tells the reader "you paused because there were no callbacks, so auto-resume when someone registers one." But when the reader is paused because of `start_paused=True` (an explicit pause at startup), that flag is set differently, and `register()` doesn't auto-resume.

The fix: after registering the listener, manually call `_socket_reader.resume(force=True)` to wake up the thread. Without this line, the reader sits there forever doing nothing, and the bot never receives any voice packets. This was the bug that took 5 debugging sessions to find.

### Chapter 5: DAVE — The Encryption That Almost Killed the Project

Just when the packet interception approach was working, Discord threw a curveball: **DAVE (Discord Audio Video End-to-End Encryption).**

DAVE is Discord's newer, stronger encryption system for voice calls. Under DAVE, voice audio is encrypted not just once (with NaCl for transport) but **twice** — once with NaCl and once with DAVE's own end-to-end encryption using the MLS (Messaging Layer Security) protocol.

Here's the problem: NaCl encryption uses a single shared key for the entire voice channel. Every participant gets the same key during the voice handshake. That's why our packet interception could decrypt it — we had the key.

DAVE is different. Each participant has their **own** encryption key. When Alice speaks, her audio is encrypted with Alice's key. The bot can only decrypt audio encrypted with the bot's own key. To decrypt Alice's audio, the bot needs Alice's key — but MLS distributes keys through a complex handshake protocol, and the per-sender keys change over time (a process called "ratcheting").

In practice, this meant: our NaCl decryption succeeded (we got the outer layer off), but the result was still gibberish — DAVE-encrypted Opus that we couldn't decode.

**The davey experiment:** Discord uses a Python library called `davey` internally for DAVE operations. We checked if `davey` was installed (it was — discord.py bundles it) and found it has a `decrypt()` method that takes a user ID and encrypted data. The idea: iterate through all known user IDs in the DAVE session, try to decrypt with each one, and when one works, cache that mapping.

This actually worked for some packets. But the DAVE session's key state ratchets — if the bot misses one packet from Alice, the key advances and decryption fails for all subsequent packets. The mapping becomes stale. The system becomes a constant game of catch-up.

### Chapter 6: The Pivot to Text-to-Voice

After weeks of wrestling with the voice pipeline, a realization hit: **the simplest solution was right in front of us the whole time.**

People already type messages in Discord. That's what Discord is for. The bot can just read those text messages, send them to the AI, and speak the response. No packet interception. No NaCl decryption. No DAVE headaches. No Opus decoding. No VAD tuning. No STT latency.

The text-to-voice approach:

1. User types a message → `on_message` event fires
2. Message text goes to DeepSeek AI → response comes back
3. Response text goes to Google TTS → MP3 file generated
4. MP3 plays through FFmpeg into the voice channel

That's four steps. All of them are reliable. All of them use well-tested, documented APIs. There's no threading, no socket interception, no encryption, no fragile internal APIs. It just works.

But here's the important part: **we didn't delete the voice pipeline code.** All of it — the socket listener, the NaCl decryptor, the Opus decoder, the DAVE experiment, the VAD, the STT engine, the conversation state machine — it's all still in the codebase. It's fully functional and documented. If Discord ever provides an official voice receive API, or if someone wants to tinker with the experimental mode, everything is there.

### Chapter 7: The Technical Stack (What Each Piece Does)

Here's every piece of software this bot uses and why:

| Piece | Role | Why This One? |
|-------|------|--------------|
| **Python 3.10+** | Programming language | Fast to write, huge ecosystem, perfect for Discord bots |
| **discord.py** | Talks to Discord's servers | The standard library. Handles login, messages, voice, everything |
| **OpenAI Python SDK** | Talks to DeepSeek's AI API | DeepSeek's API is compatible with OpenAI's format, so we can use their SDK |
| **gTTS** (Google TTS) | Converts text to speech | Free, no API key needed, sounds decent |
| **SpeechRecognition** | Converts speech to text (voice mode) | Free Google STT, supports many languages |
| **PyNaCl** | Voice encryption/decryption | Required by discord.py for voice channels |
| **FFmpeg** | Audio format conversion and playback | The universal audio Swiss Army knife |
| **davey** | DAVE E2EE operations (experimental) | Bundled with discord.py, used for MLS decryption |
| **python-dotenv** | Reads .env config files | Standard way to handle secrets |

### Chapter 8: Architecture Decisions (Why We Built It This Way)

Every programming project involves tradeoffs. Here are the key decisions made in this project and the reasoning behind each one:

**Why gTTS instead of a fancier TTS engine?**

gTTS (Google Text-to-Speech) was chosen because it's free, requires no API key, and works reliably. The alternatives:
- ElevenLabs: Amazing quality, but requires a paid API key and adds latency
- edge-tts (Microsoft): Better voices than gTTS, free, but requires spawning a browser subprocess — complex and fragile
- pyttsx3: Works offline, but voices sound robotic

gTTS is the "good enough" option. The voices are clear and natural enough for short responses. The code has hooks for swapping to edge-tts later if someone wants to upgrade.

**Why energy-based VAD instead of machine learning VAD?**

Voice Activity Detection (figuring out if audio contains speech or silence) can be done two ways:
1. Energy-based: Just measure how loud the audio is. Above a threshold = speech. Simple math, zero dependencies.
2. ML-based (webrtcvad, Silero VAD): Train a neural network to recognize speech patterns. More accurate but requires downloading a model and running inference.

For a project where voice mode is experimental, the energy-based approach is the right tradeoff. It's one threshold value to tune instead of a whole ML pipeline.

**Why a custom config system instead of using a library?**

The config only has about 12 settings. Using a library like Pydantic or Dynaconf would add a dependency for something that takes 200 lines of straightforward Python. The `ConfigManager` loads JSON, merges in environment variables, validates the required fields, and provides attribute access. That's it.

**Why run STT in a thread instead of asyncio?**

The `speech_recognition` library's `recognize_google()` function makes a regular HTTP request to Google's servers. It's a "blocking" call — while it waits for Google to respond, nothing else can happen. In an async Python program, blocking the event loop freezes the entire bot.

The solution: run the blocking call in a separate thread using `ThreadPoolExecutor`. The event loop stays responsive, and when the thread finishes, the result is handed back to the async world.

### Chapter 9: File-by-File Breakdown

Every file in this project, explained in plain English:

---

#### `main.py` — The Front Door

This is the file you run to start the bot. When you type `python main.py`, this is what executes.

**What it does, step by step:**

1. Prints the big ASCII art banner (the VOICE AI COMPANION logo you see in the terminal)
2. Loads the configuration from `config.json` and any `.env` file
3. Checks that you've actually put your Discord bot token and DeepSeek API key in the config — if not, it prints helpful instructions and stops
4. Creates the bot object (an instance of the `CompanionBot` class from `bot.py`)
5. Connects to Discord
6. Waits forever, processing messages and commands, until you press Ctrl+C
7. On Ctrl+C, shuts down cleanly — disconnects from all voice channels, closes connections

**Key design detail:** The config is loaded BEFORE the bot is created. This means if your token is wrong, you get a clear error message immediately instead of a confusing Discord connection error 30 seconds later.

---

#### `bot.py` — The Brain

This file contains the `CompanionBot` class — the core of the entire project. If the bot were a person, this file would be their brain and nervous system.

**Key parts:**

- **`__init__()`**: Sets up the bot's identity. Configures which Discord events the bot cares about (messages, voice state changes, guild info). Creates the LLM client and TTS engine.

- **`on_ready()`**: Called automatically when the bot successfully connects to Discord. Syncs all slash commands so they appear in users' Discord clients.

- **`on_message(message)`**: This is the heart of the text-to-voice feature. Called EVERY time ANY message is sent in ANY channel the bot can see. It checks:
  - Is the message from another bot? If yes, ignore it (prevents bot-to-bot loops)
  - Is this guild active? (did someone run `/listen`?)
  - Is the bot currently in a voice channel?
  - Is the message not empty and not a slash command?
  - If all checks pass: send the text to the AI, get a response, speak it in VC

- **`activate_guild()` / `deactivate_guild()`**: Track which servers have text-to-voice mode turned on. Uses a Python set (a collection of unique numbers) for O(1) lookup.

---

#### `voice_cog.py` — The Slash Commands

This file defines all the slash commands users interact with. In discord.py, slash commands are organized into "cogs" (think of them as groups of related commands).

**Each command and its safety checks:**

- **`/join`**: Checks you're in a server, checks you're in a voice channel, connects the bot, activates the guild. If the bot is already in a different channel, it moves.

- **`/leave`**: Checks the bot is actually connected, deactivates text-to-voice, disconnects.

- **`/listen`**: Activates text-to-voice without moving the bot. Requires the bot to already be in a VC.

- **`/stop`**: Deactivates text-to-voice. Bot stays in VC but stops responding.

- **`/say <message>`**: Bypasses the AI entirely. Takes your text, converts it directly to speech. Good for announcements.

- **`/ask <question>`**: Takes your question, sends it to DeepSeek, speaks the answer. Shows you a preview of the response in a private (ephemeral) message.

All command responses to the user are ephemeral — only the person who ran the command sees them. This keeps channels clean.

---

#### `llm.py` — The AI Brain Interface

This file wraps the OpenAI Python SDK to talk to DeepSeek's API. It's the bridge between your Discord messages and the AI.

**What it handles:**

- **Sending messages to the AI**: The `chat()` method takes a list of messages, sends them to `https://api.deepseek.com`, and returns the AI's response.
- **Conversation history**: Keeps track of recent messages so the AI has context. "What's the weather?" → "It's nice out." → "What about tomorrow?" — the AI knows "it" refers to the weather because the history is preserved.
- **Token management**: AI models have limits on how much text they can process at once (called a "context window"). This code estimates how many "tokens" (roughly, word-pieces) the conversation is using and trims old messages if needed.
- **Error handling**: If DeepSeek's servers are busy (rate limiting), it retries with increasing delays (2 seconds, then 4, then 8). If the API key is wrong, it gives a clear error message.
- **Streaming**: The `chat_stream()` method receives the AI's response word-by-word as it's generated, rather than waiting for the complete response. This reduces perceived latency.

---

#### `tts.py` — The Voice

This file handles everything related to turning text into audio and playing it into Discord.

**The generation and playback process:**

1. `speak(text, voice_client)` is called with the AI's response
2. The text is sent to Google's TTS servers via gTTS (running in a background thread so it doesn't freeze the bot)
3. Google returns an MP3 file, saved to a temporary folder
4. The MP3 is handed to FFmpeg, which converts it to raw PCM audio that Discord understands
5. `voice_client.play()` sends that PCM audio into the voice channel
6. When playback finishes, the temporary MP3 file is automatically deleted

**The `after` callback trick:** Discord's `play()` method accepts an `after` parameter — a function that gets called when playback ends. The bot uses this to:
- Clean up the temp file (preventing disk space leaks)
- Signal that playback is done (so the bot can speak the next response if one is queued)

---

#### `audio_capture.py` — The Ears (Voice Mode)

This file captures audio from your computer's microphone (or system audio output) for the experimental voice mode.

**Two capture methods, auto-selected:**

1. **sounddevice** (preferred): A clean Python library that directly accesses your microphone. Produces a stream of raw PCM audio samples.

2. **ffmpeg subprocess** (fallback): Spawns an external ffmpeg process that captures from the default audio device. On Windows, it can be configured to capture from "Stereo Mix" or other loopback devices — this is how the bot can "hear" what Discord is playing through your speakers.

**The VAD (Voice Activity Detection) state machine:**

The capture loop reads audio in small chunks (1024 samples, about 64 milliseconds at 16kHz). For each chunk:

1. Calculate the RMS energy (how loud it is)
2. If loud enough → speech detected! Add to the utterance buffer.
3. If quiet and we're currently in speech → still add to buffer (might be a brief pause between words)
4. If quiet for too long (1.2 seconds by default) OR the utterance is too long (30 seconds max) → the utterance is complete! Dispatch it to the callback.
5. If quiet and not in speech → discard (just background noise)

This is a dead-simple state machine: two states (silence / speaking), one threshold, one timeout. It works surprisingly well in quiet environments.

**On Windows, the device detection prioritizes loopback devices** (Stereo Mix, What U Hear, Wave Out Mix) over microphones. A loopback device captures whatever is playing through your speakers — which includes Discord voice chat audio. This means the bot can "hear" other people in the Discord call when using the experimental voice mode, without needing to intercept encrypted packets.

---

#### `discord_receiver.py` — The Packet Interceptor (Experimental)

This is the most technically complex file in the project. It intercepts raw UDP voice packets from Discord's voice socket, decrypts them, decodes the Opus audio, and feeds it through VAD — bypassing discord.py's complete lack of a voice receive API.

**The full packet processing pipeline:**

1. **Socket listener registration**: Registers a callback with discord.py's internal `SocketReader` thread via `VoiceConnectionState.add_socket_listener()`. The callback fires on every raw UDP packet.

2. **RTP header parsing**: Extracts the 12-byte RTP header to read the SSRC (who is speaking) and payload type (should be 0x78 = Opus).

3. **SSRC filtering**: Skips packets from the bot's own SSRC to prevent processing its own TTS output as user speech.

4. **NaCl decryption**: Uses PyNaCl to decrypt the packet payload with the secret key from the voice server handshake. Supports all four Discord encryption modes:
   - `xsalsa20_poly1305` — nonce from RTP header (deprecated)
   - `xsalsa20_poly1305_suffix` — nonce at end of payload (deprecated)
   - `xsalsa20_poly1305_lite` — 4-byte nonce prefix (deprecated)
   - `aead_xchacha20_poly1305_rtpsize` — modern AEAD mode with RTP header as AAD

5. **DAVE E2EE decryption** (if active): Checks if Discord's End-to-End Encryption is active. If so, attempts to decrypt via `dave_session.decrypt(user_id, "audio", payload)`. Uses `_dave_discover_ssrc()` to brute-force the SSRC-to-user-ID mapping — tries every known DAVE user ID until decryption succeeds, then caches the mapping.

6. **Opus decoding**: Uses discord.py's built-in Opus decoder (ctypes bindings to libopus) to convert Opus frames to 48kHz 16-bit PCM.

7. **Resampling**: Averages every 3 samples to downsample from 48kHz to 16kHz, matching what the STT engine expects.

8. **VAD processing**: Same energy-based VAD as `audio_capture.py`, dispatching complete utterances for transcription.

**Thread safety**: The socket listener callback runs on discord.py's internal `SocketReader` thread. PCM data must be transferred to the asyncio event loop safely. This is done via `loop.call_soon_threadsafe(queue.put_nowait, data)` — a thread-safe way to schedule work on the event loop.

---

#### `stt.py` — Speech Recognition (Voice Mode)

Converts the PCM audio from either `audio_capture.py` or `discord_receiver.py` into text.

**The transcription pipeline:**

1. Receive raw PCM bytes (16kHz, 16-bit, mono)
2. Write them to a temporary WAV file (with proper RIFF header)
3. Read the WAV file through `speech_recognition.AudioFile` — this is important because it handles audio format detection and conversion properly
4. Call `recognize_google()` which encodes the audio as FLAC and sends it to Google's free speech recognition API
5. Google returns the transcribed text
6. Delete the temporary WAV file

**Why the WAV file round-trip?** Early versions of this code passed raw PCM bytes directly to the recognizer via `sr.AudioData(frame_data, sample_rate, sample_width)`. This caused intermittent "Bad Request" errors from Google. The WAV file approach is slightly slower (disk I/O) but 100% reliable — the WAV container has proper headers that tell the recognizer exactly what the audio format is, so Google's FLAC encoder never gets confused.

---

#### `conversation.py` — The Orchestrator (Voice Mode)

This file wires everything together for the voice conversation pipeline. It's a state machine that cycles through five states:

```
IDLE → LISTENING → TRANSCRIBING → THINKING → SPEAKING → (back to LISTENING)
```

- **IDLE**: Nothing is happening. Waiting for `/listen` to be used.
- **LISTENING**: Audio capture is active. Waiting for a complete utterance.
- **TRANSCRIBING**: An utterance was detected. STT is running.
- **THINKING**: Text was transcribed. LLM is generating a response.
- **SPEAKING**: AI response is ready. TTS is playing it in voice chat.

The state machine handles errors gracefully. If STT fails (nobody was actually speaking, or Google's API is down), it goes back to LISTENING. If the LLM fails, it goes back to LISTENING. The bot never crashes — it just logs the error and keeps waiting.

**Per-guild isolation**: Each Discord server gets its own independent state machine. This means the bot can be in a voice call in Server A while simultaneously listening to text messages in Server B.

---

#### `config_manager.py` — Configuration

Loads settings from `config.json` and environment variables, with validation.

**Merge order (last one wins):**
1. Built-in defaults (hardcoded in the class)
2. `config.json` values
3. Environment variables (`.env` file or system env vars)

**Validation checks:**
- Both `discord_token` and `ai_api_key` (or `deepseek_api_key` for backwards compat) must be present and not placeholders
- They must not be placeholder values ("YOUR_BOT_TOKEN_HERE" etc.)
- The config file must exist and be valid JSON

---

#### `audio_utils.py` — Audio Math

A collection of pure-Python audio processing functions with zero dependencies:

- `calculate_energy(pcm_chunk)`: Compute how loud a chunk of audio is (RMS — root mean square)
- `create_wav_header(data_size, sample_rate)`: Generate the 44-byte header that makes raw PCM into a valid .wav file
- `pcm_to_wav_bytes(pcm_data)`: Wrap raw PCM in a complete WAV container
- `trim_silence(pcm_data, threshold)`: Remove silence from the beginning and end of an audio segment

All of these use only the Python standard library (`struct`, `math`, `wave`, `io`). No numpy, no scipy, no heavy dependencies.

---

#### `prompts.py` — The AI's Personality

Contains the system prompt that tells DeepSeek **how** to respond. The prompt instructs the AI to:

1. Keep responses short (1-3 sentences max) — long responses sound terrible when spoken
2. Use natural, casual language with contractions (don't, I'm, you're) — robotic formal language sounds weird in voice
3. Never use markdown formatting (no asterisks, bold, code blocks) — TTS engines try to pronounce those characters
4. End with a follow-up or question — keeps the conversation flowing naturally

---

### Chapter 10: The Full Data Flow (Text Mode)

When you type "what's 2 plus 2" in Discord, here's exactly what happens inside the code:

```
1. Discord sends a MESSAGE_CREATE event to the bot's WebSocket connection
   
2. discord.py receives the event, creates a discord.Message object, 
   and calls CompanionBot.on_message(message)

3. on_message checks:
   - message.author.bot? → False (you're not a bot) → continue
   - message.guild.id in self._active_guilds? → True (/listen was used) → continue  
   - guild.voice_client is connected? → True → continue
   - message.content is not empty? → "what's 2 plus 2" → continue
   - message.content starts with "/"? → False → continue

4. self._llm.chat([{"role": "user", "content": "what's 2 plus 2"}])
   → HTTP POST to https://api.deepseek.com/v1/chat/completions
   → Request body includes the system prompt + your message + conversation history
   → DeepSeek responds: {"choices": [{"message": {"content": "2 plus 2 is 4!"}}]}
   → LLMClient extracts "2 plus 2 is 4!" and appends it to history

5. self._tts.speak("2 plus 2 is 4!", voice_client)
   → gTTS sends "2 plus 2 is 4!" to Google's TTS API
   → Google returns an MP3 file → saved to %TEMP%/voice-companion-tts/tts-<random>.mp3
   → discord.FFmpegPCMAudio is created from the MP3 file
   → voice_client.play(source) starts streaming audio to Discord
   → FFmpeg transcodes MP3 → PCM in real-time
   → Discord relays the audio to everyone in the voice channel
   → after-callback fires: deletes the temp MP3 file

6. wait_until_done() resolves → bot is ready for the next message
```

Total time: typically 2-5 seconds from typing to hearing the response.

---

## Setup Guide: From Zero to Working Bot

This guide assumes you have never set up a Discord bot before. Every step is explained.

### What You Need Before Starting

1. **A computer** running Windows, Mac, or Linux
2. **Python 3.10 or newer** installed. To check: open a terminal/command prompt and type `python --version`. If it says 3.10 or higher, you're good. If not, download Python from [python.org](https://python.org).
3. **FFmpeg installed.** FFmpeg is a tool for processing audio. The bot needs it to convert MP3 files into audio Discord can play.
   - Windows: Download from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) (get the "full" build), extract the zip, add the `bin` folder to your PATH
   - Mac: `brew install ffmpeg`
   - Linux: `sudo apt install ffmpeg` or equivalent
   - Verify it works: open a terminal and type `ffmpeg -version`. You should see version info.
4. **A Discord account** and a server where you have permission to add bots
5. **About $5** — DeepSeek's API charges per use, but it's very cheap (fractions of a cent per message)

### Step 1: Get the Code

Download or clone the project to your computer. You should have a folder called `voice-companion` with all the files inside.

### Step 2: Install Python Dependencies

Open a terminal in the `voice-companion` folder and run:

```bash
pip install -r requirements.txt
```

This downloads and installs all the Python libraries the bot needs. You'll see a bunch of progress bars. If anything fails with a red error, read the error message — usually it's PyNaCl needing Visual C++ Build Tools on Windows.

### Step 3: Create Your Discord Bot

1. Go to [discord.com/developers/applications](https://discord.com/developers/applications) in your browser
2. Click the blue **"New Application"** button in the top right
3. Give your bot a name (this is what shows up in Discord) and click Create
4. In the left sidebar, click **"Bot"**
5. Click **"Reset Token"** and then **"Copy"** — save this token somewhere safe. This is your bot's password. Anyone with this token can control your bot.
6. Scroll down to **"Privileged Gateway Intents"** and turn ON:
   - **MESSAGE CONTENT INTENT** (required — lets the bot read messages)
   - **SERVER MEMBERS INTENT** (optional but recommended)
7. In the left sidebar, click **"OAuth2"** then **"URL Generator"**
8. Under **"Scopes"**, check: `bot` and `applications.commands`
9. Under **"Bot Permissions"**, check: `Connect`, `Speak`, `Use Voice Activity`, `Read Messages`, `Send Messages`
10. Scroll down and copy the generated URL at the bottom
11. Open that URL in your browser and select your server from the dropdown. Click Authorize.

Your bot should now appear in your Discord server's member list (offline — that's fine, you haven't started it yet).

### Step 4: Get an AI API Key

The bot supports **DeepSeek** and **ChatGPT (OpenAI)**. Pick one:

**Option A — DeepSeek (cheaper, default):**

1. Go to [platform.deepseek.com](https://platform.deepseek.com)
2. Sign up, add payment info (pay-as-you-go, fractions of a cent per message)
3. Go to **API Keys** → **Create new key** → copy it

**Option B — ChatGPT / OpenAI:**

1. Go to [platform.openai.com/api-keys](https://platform.openai.com/api-keys)
2. Sign up or log in, add payment info
3. Click **Create new secret key** → copy it

### Step 5: Configure the Bot

Open `config.json` in any text editor. Replace the placeholders:

**For DeepSeek (cheaper):**
```json
{
    "discord_token": "PASTE_YOUR_DISCORD_TOKEN_HERE",
    "api_provider": "deepseek",
    "ai_api_key": "PASTE_YOUR_DEEPSEEK_KEY_HERE",
    "tts_lang": "en",
    "cooldown_seconds": 1.0,
    "log_level": "INFO"
}
```

**For ChatGPT / OpenAI:**
```json
{
    "discord_token": "PASTE_YOUR_DISCORD_TOKEN_HERE",
    "api_provider": "openai",
    "ai_api_key": "PASTE_YOUR_OPENAI_KEY_HERE",
    "tts_lang": "en",
    "cooldown_seconds": 1.0,
    "log_level": "INFO"
}
```

The only fields you MUST change are `discord_token`, `api_provider`, and `ai_api_key`. The model and API URL are auto-detected from the provider — no need to set them unless you want to override.

**Never share `config.json` or commit it to GitHub.** The `.gitignore` file already excludes it, but double-check before pushing anything public.

### Step 6: Start the Bot

In your terminal, from the `voice-companion` folder:

```bash
python main.py
```

You should see:

```
     __     __        __   _     ____                                          _
     \ \   / /__  ___(  ) / \   / ___|___  _ __ ___  _ __ ___   ___  ___ ___ (_)_ __
      \ \ / / _ \/ __  / / _ \ | |   / _ \| '_ ` _ \| '_ ` _ \ / _ \/ __/ __|| | '_ \
       \ V /  __/ /  / / ___ \| |__| (_) | | | | | | | | | | |  __/ (__\__ \| | | | |
        \_/ \___/_/  /_/_/   \_\\____\___/|_| |_| |_|_| |_| |_|\___|\___|___/|_|_| |_|
                                        Voice AI Companion

[voice-companion] Starting Voice AI Companion ...
[companion.bot] Setup complete
[companion.bot] Ready — MyBot#1234 | 1 guild(s) | 6 cmd(s)
```

The bot is now online! In Discord, you should see it appear as online in your member list. Type `/` in any text channel and you should see the bot's commands.

### Step 7: Use It

1. Join a voice channel in your Discord server
2. Type `/join` in any text channel → the bot enters your voice channel
3. Type any message in any text channel → the bot speaks the AI's response in voice chat!
4. Type `/stop` to pause, `/listen` to resume, `/leave` to disconnect

---

## Frequently Asked Questions

### "The bot joined but doesn't respond to my messages"

Did you run `/listen` (or `/join`, which auto-activates)? The bot only responds when the guild is marked as active. Check the terminal logs — if you see your message content logged but no AI response, the issue is with the DeepSeek API. If you don't see your message logged at all, the guild isn't active.

### "The bot responds but there's no audio in the voice channel"

This is almost always an FFmpeg issue. The bot uses FFmpeg to play audio. Check:
- Is FFmpeg installed? Run `ffmpeg -version` in a terminal
- Does the bot have `Speak` permission in the voice channel?
- Is the bot muted or deafened? Right-click the bot in the voice channel and check
- Check the terminal for "FFmpeg not found" or "Playback error" messages

### "Can I use this with ChatGPT instead of DeepSeek?"

Yes! Set `api_provider` to `"openai"` in config.json and put your OpenAI API key in `ai_api_key`. The model and base URL are auto-detected — no need to set them manually. You can also override the model: set `ai_model` to `"gpt-4o"` or `"gpt-3.5-turbo"`.

```json
{
    "api_provider": "openai",
    "ai_api_key": "sk-your-openai-key-here"
}
```

### "Can multiple servers use the bot at the same time?"

Yes. The bot tracks active guilds independently. Server A can have the bot in voice while Server B has it just reading messages.

### "Does this cost money?"

DeepSeek charges for API usage, but it's very cheap — typically less than $0.01 per conversation. Google TTS (gTTS) is free. Discord bots are free. The only cost is your DeepSeek API usage.

### "Why does the bot sometimes take a while to respond?"

Several things can add latency:
- DeepSeek's servers might be busy (the LLM client retries automatically)
- Google TTS takes a moment to generate audio for longer responses
- Your internet connection affects how fast the MP3 downloads and plays

The `cooldown_seconds` config option adds a pause between responses to feel more natural. Set it to 0 for instant responses.

### "Can I change the bot's personality?"

Edit `companion/prompts.py` and modify the `SYSTEM_PROMPT` variable. This is the instruction that tells the AI how to behave. Make it funny, serious, roleplay a character, whatever you want. Just restart the bot after editing.

### "What do all the config options mean?"

| Setting | What it does | Recommended value |
|---------|-------------|-------------------|
| `discord_token` | Your bot's login password | From Discord Developer Portal |
| `api_provider` | `"deepseek"` or `"openai"` | `"deepseek"` |
| `ai_api_key` | Your AI API key (both providers) | From platform.deepseek.com or platform.openai.com |
| `ai_model` | Model override (`"auto"` = use provider default) | `"auto"` |
| `ai_base_url` | API URL override (`"auto"` = use provider default) | `"auto"` |
| `tts_lang` | Language for the bot's voice | `en` for English, `es` for Spanish, etc. |
| `tts_slow` | Slow down the voice? | `false` (normal speed) |
| `cooldown_seconds` | Pause between responses | `1.0` (1 second feels natural) |
| `log_level` | How much detail in terminal logs | `INFO` (change to `DEBUG` if troubleshooting) |

### "I broke something, how do I fix it?"

1. Check the terminal — Python error messages look scary but usually tell you exactly what went wrong
2. Common fixes:
   - `ModuleNotFoundError`: Run `pip install -r requirements.txt` again
   - `LoginFailure`: Your Discord token is wrong. Check config.json
   - `FFmpeg not found`: Install FFmpeg and make sure it's on your PATH
   - Slash commands not appearing: Wait a few minutes. Global sync can be slow
3. If all else fails: delete the `voice-companion` folder, re-download, and set up fresh

---

## Modifying the Bot (For Beginners)

If you want to customize the bot but don't know Python, here are the easy things you can change:

### Change the AI's personality

Open `companion/prompts.py` in Notepad. Find the text that says `SYSTEM_PROMPT = """..."""`. Replace everything between the triple quotes with your own instructions. Examples:

- Make it a pirate: "You are a pirate. Talk like a pirate. Say 'arrr' and 'matey'."
- Make it a cat: "You are a cat. Meow occasionally. Act like a cat."
- Make it a professor: "You are a professor. Use academic language. Reference studies."

Save the file, restart the bot.

### Change the bot's voice

In `config.json`, change `tts_lang` to a different language code:
- `en` = English
- `es` = Spanish
- `fr` = French
- `de` = German
- `ja` = Japanese
- `ko` = Korean

### Change the response speed

In `config.json`, change `cooldown_seconds`:
- `0` = instant responses (can feel robotic)
- `0.5` = quick pause
- `1.0` = natural feeling (default)
- `2.0` = slow, relaxed

### Change how the bot responds

In `companion/bot.py`, find the `on_message` function. You can add conditions. For example, to make the bot only respond to messages containing "hey bot":

Find the line that says `text = message.content.strip()` and add below it:
```python
if "hey bot" not in text.lower():
    return
```

Now the bot only responds when someone says "hey bot."

---

## Project Structure

```
voice-companion/
├── main.py                          # Run this to start the bot
├── config.json                      # Your tokens and settings (gitignored!)
├── .env.example                     # Example environment variables
├── .gitignore                       # Tells git not to track secrets/cache
├── requirements.txt                 # List of Python packages needed
├── LICENSE                          # MIT with attribution requirement
├── README.md                        # You're reading it
└── companion/                       # All the bot's code
    ├── __init__.py                  # Makes this folder a Python package
    ├── bot.py                       # The bot itself (messages, voice, lifecycle)
    ├── voice_cog.py                 # Slash commands (/join, /leave, etc.)
    ├── llm.py                       # Talks to DeepSeek AI
    ├── tts.py                       # Converts text to speech (gTTS + FFmpeg)
    ├── stt.py                       # Converts speech to text (Google STT)
    ├── audio_capture.py             # Captures mic/loopback audio + VAD
    ├── discord_receiver.py          # Intercepts Discord voice packets
    ├── conversation.py              # Orchestrates the voice pipeline
    ├── audio_utils.py               # Audio math helpers (pure Python)
    ├── config_manager.py            # Loads and validates config
    └── prompts.py                   # The AI's personality instructions
```

---

## Requirements

### Python Packages (installed via `pip install -r requirements.txt`)

| Package | Minimum Version | Why It's Needed |
|---------|----------------|-----------------|
| discord.py[voice] | 2.3.0 | Connecting to Discord, voice channels |
| gTTS | 2.5.0 | Google Text-to-Speech |
| SpeechRecognition | 3.10.0 | Google Speech Recognition (voice mode) |
| PyNaCl | 1.5.0 | Voice channel encryption |
| pydub | 0.25.0 | Audio format utilities |
| openai | 1.0.0 | Talking to DeepSeek's API |
| edge-tts | 6.1.0 | Alternative TTS backend (optional) |
| python-dotenv | 1.0.0 | Loading .env files |

### System Software

- **Python 3.10 or newer**
- **FFmpeg** (must be on your system PATH)

---

## License

MIT with Strong Attribution Requirement — see the [LICENSE](LICENSE) file for complete legal text.

**In plain English:**
- You can use this code for anything — personal, commercial, educational
- You can modify it, share it, sell products using it
- BUT: if you publish it or deploy it publicly, you MUST give credit to the original author **"yahama"** somewhere visible — in the README, in your repo, in the bot's help/about command, or similar
- You can't claim you wrote it
- There's no warranty — if it breaks, that's on you

Copyright (c) 2026 yahama

---

## Contributors

- **yahama** — creator, architecture, and all code
- **Claude (Anthropic)** — AI-assisted development, debugging, documentation, and code generation via Claude Code

---

*Built with Python, discord.py, Google TTS, and way too much debugging.*

*Built with Python, discord.py, Google TTS, and way too much debugging.*
