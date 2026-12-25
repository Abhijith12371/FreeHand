<div align="center">

<img src="website/img/logo.svg" width="110" alt="Freehand logo">

# Freehand

**Tell your computer what to do.**<br>
Freehand is a free Windows app that listens to you, looks at your screen, then clicks and types for you.

[![Download for Windows](https://img.shields.io/badge/Download-Windows_10_and_11-5b3ff0?style=for-the-badge)](https://github.com/Abhijith12371/FreeHand/releases/latest/download/Freehand-Setup.exe)
[![Website](https://img.shields.io/badge/Website-Open-1b1c3a?style=for-the-badge)](https://freehand-vf8f.onrender.com/)

</div>

| Fills in a form, then asks before it submits | "Delete this cube, add a monkey head, and make it smooth" |
| --- | --- |
| ![A filled-in practice form. Freehand asks whether to click Submit application, with Allow and Don't allow buttons.](docs/asks-first.jpg) | ![Blender with a smooth monkey head where the cube was, and Freehand's message saying it is done.](docs/blender.jpg) |

Real recordings, using DeepSeek. The form and the details in it are made up.

## What it can do

- **Fill in forms** with details you saved once, and ask before it submits them.
- **Use real websites.** In our demo it found an internship on a live job board, got past a pop-up and listed what the company wants.
- **Work in your apps.** In Blender it deleted a cube, added a monkey head and smoothed it, all from one sentence.
- **Change course.** Say something new while it works, and it follows you.
- **Stop at once.** Move the mouse and it waits. Press Esc twice and it stops.
- **Run on the AI you choose:** free online, your own key, or a model on your own PC.

It is still early and does make mistakes, so watch what it does.

**Needs:** Windows 10 or 11. For the local model, also [Ollama](https://ollama.com) 0.40 or newer
and a graphics card with 6 GB of memory (we tested on an RTX 4050 laptop).

Freehand is an independent project inspired by the idea of voice computer use. It is not made by or connected to
OpenAI, and shares no code, branding or design with ChatGPT or Skydive.

## Start

1. Open `Freehand-Setup.exe` and press **Install**. It needs about 450 MB and no administrator. Windows may warn you because the
   file isn't signed: choose **More info**, then **Run anyway**. Settings live in `%LOCALAPPDATA%\Freehand`.
   Or start from this folder with `Freehand.bat`, which needs Python 3.10 to 3.13 (it offers to install it) and 0.6 GB, or 2.6 GB
   with an NVIDIA graphics card. Only this way does speech recognition use the NVIDIA card; the installed one uses the processor.
2. The first time, Freehand asks which AI should do the thinking. **Free online** needs no key and no account. See
   [Choose the AI](#choose-the-ai) for the others. You can change it at any time under **Brain**.
3. Click **Talk** or press **Ctrl+Alt+Space**, and speak. The first time, it offers to download the speech model.

| To | Do |
| --- | --- |
| Open the window | Click **Open** on the bar, or the icon near the clock |
| Put Freehand on your desktop | **Controls**, then **Add to desktop and Start menu** |
| Move the bar | Drag the wavy line on its left, or any empty part of it. Double-click the line to put it back |
| Start or stop listening | Ctrl+Alt+Space |
| Stop immediately | Esc twice, the Stop button, or say "stop" / "रुको" / "நிறுத்து" / "para"... |
| Take over | Move the mouse. Freehand waits, then looks again |
| Change direction | Say or type something new while it works. It drops what it is doing and follows you |

## Choose the AI

Set this under **Brain**. Keys are kept in Windows Credential Manager. With the local model, and speech set to this PC,
your screen and voice stay on your PC. With an online AI, words or pictures from your screen go to that company; see [Safety](#safety).

- **DeepSeek** is quick and low cost. It needs a key with some balance from
  https://platform.deepseek.com. It sees pictures of your screen and remembers the whole task. Turn off **Let DeepSeek see
  the screen** for a quicker, cheaper mode that only reads words. Both finished all 24 of our practice tasks on a
  simulated PC, at about 1.5 and 0.8 seconds a step (one run; we had tuned the instructions on some of those tasks).
- **Claude** sees your screen. It needs an API key from https://platform.claude.com
  (usage is billed). Alternatively sign in with `ant auth login`
  (CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart).
- **OpenAI, Google Gemini, Groq, Mistral, xAI Grok, Together AI, Fireworks AI, Cerebras** work the same way as DeepSeek,
  in words only. Save your key and pick a model from the list. We checked that their addresses answer, but have not run
  tasks with them.
- **Another service** takes any address that works like OpenAI's API, including programs on your own PC such as LM Studio.
- **OpenRouter** is free and private. It needs a free key from https://openrouter.ai/keys. Pictures of your screen stay
  on this PC: Windows reads the text on it, and only the text is sent, to free models listed as keeping nothing.
  OpenRouter allows 50 free requests a day, about one per step, or 1,000 once you have ever bought 10 credits. It
  cannot see pictures or icons, and small text can be misread.
- **Free online** needs no key, account or payment. It uses free models through
  [Kilo Gateway](https://kilo.ai/docs/gateway) and switches between them when one is busy. If all are busy it waits
  and carries on by itself, for up to an hour. It is slower and makes more mistakes than the paid brains. The
  free allowance is shared by your internet connection and can run out for a while; its size is not published. A free
  OpenRouter key keeps it going when that happens, and a free key from https://z.ai adds one more model.
- **Cloudflare** runs the same careful steps as the local model, but on your own free
  [Cloudflare Worker](https://developers.cloudflare.com/workers-ai/), so your graphics card stays free. Create a worker,
  paste in `cloudflare/worker.js`, add a Workers AI binding named `AI` and a long random secret named `API_KEY`, then put the
  worker's address and that secret under **Brain**. The free allowance is 10,000 neurons a day; we estimate about 600 steps.
  When it runs out, the local model takes over if you have it. With Gemma 4 26B it finished 23 of our 24 practice tasks on a
  simulated PC (one run, after tuning on some of them). In two of the 23 it did the job but then did not notice it was done.
- **Local model** is free and private, through [Ollama](https://ollama.com), and needs no internet. It works from the
  controls Windows lists and the text Windows reads off the screen, so it cannot see pictures or icons. How well it does
  depends on the model. Install the one we recommend with `ollama pull qwen3.5:4b` (3.3 GB). See **Results** below.

## Jobs, forms and files

Under **About you**, choose your resume and fill in your details once (name, email, phone, city, the job you want, years of
experience). Freehand uses them in forms instead of asking. It finds other files by rough name and asks before giving
any file except your saved resume to a website. You still click **Allow** before an application is submitted.

If it feels slow, set **Thinking** to **None, fastest**. It then makes more mistakes on long tasks. `data/freehand.log` shows
how long each step took.

## Languages

By default Whisper turns your voice into text on this PC. The larger the **Speech model**, the better it copes with
accents, names and noise. If it is still not accurate enough, choose a cloud service under **Voice**.
**DeepSeek** uses the key you saved under Brain and costs about ₹5 for an hour of speech; recordings go to DeepSeek, which stores data in China.
The other two need their own key and start with free credit, no card needed:

- **Deepgram** ($200 credit). Freehand asks it not to keep or train on your recordings.
- **AssemblyAI** ($50 credit, about 160 hours) did better in the public comparisons we read. On its free plan you can't
  stop it from using your recordings for training.

If the service can't be reached, Freehand uses the Whisper model on this PC, if there is one.

Whisper detects about 100 languages by itself, separately for each sentence. If it guesses wrong for short phrases,
pick your language under **I speak**. Replies appear on screen as text. Reading them aloud is off by default; you can
turn it on under **Voice**, if Windows has a voice for that language (Windows Settings > Time & language > Speech > Add voices).

## Safety

- Send, delete, pay, publish and similar buttons, Enter in chat apps and terminals, and permanent deletes need your
  **Allow**, whatever the AI decided. Button labels are recognised in many languages, but not every one, so watch
  what it does.
- **Full access** under **Controls** turns all of those questions off. It is off until you switch it on.
- **Pause** holds everything so you can use the PC yourself. After **Resume** it looks at the screen again before it acts.
- The live picture in the window is only taken during a task, stays in memory on this PC and is dropped when the task ends.
- It refuses to type into password fields or to type card numbers.
- Web pages can contain text that tries to trick an AI. Close anything private before you start.
- With every online brain except Claude, Freehand forgets the screens and texts of a task when it ends, keeping only a
  short note of your last request and its answer until you quit. This does not delete what a company already received.
- Voice is processed on this PC unless you choose a cloud service under **Voice**. With Claude, your words, About me, the names of files it finds and pictures of the main screen go to Anthropic during a task.
  Claude Opus 5.6 requires 30-day data retention. With DeepSeek your words and pictures of the main screen go to DeepSeek, which stores data in China.
- With **DeepSeek** when **Let DeepSeek see the screen** is off, **OpenRouter**, **Cloudflare** and the other services pictures are not sent. The words on your screen are, including any password that is visible.
- With **Free online** they go to Kilo and the companies behind the free models, which may keep them and train their AI
  on them. Do not use it with private documents or accounts on screen.
- Some free models cannot see pictures and work from the list of controls and the text Windows reads off the screen. With Full access on, those may not press
  send, submit, delete or pay; Freehand waits for a model that can see the screen.

## How the local model is kept on track

A 4-billion-parameter model is quick but easily lost, so Freehand does not simply trust it:

1. Windows lists the controls, what each box contains and what is ticked, and reads the other text on the screen.
2. The model answers in a format that only allows real choices: numbers in the list, and typing only into boxes.
3. It is told after each action whether anything changed, and stops with a clear message when it is stuck.
4. Personal details must come from you, your saved details or the screen. Anything else is refused, and it has to ask you.
5. Questions about what is on the screen are read-only, so a page cannot trick it into pressing something.

## Results

A simulated PC with 24 short tasks (forms, mail, files, settings, tricks), judged by what really happened and not by what
the model says. RTX 4050 laptop, 6 GB.

| Local mode and model | First 12 tasks | 12 newer tasks | Per step |
| --- | --- | --- | --- |
| First version, llama3.2 3B | 1 | not run | 0.9 s |
| Now, qwen3.5 4B | 12 | 9 | 1.8 to 2.1 s |

We improved Freehand using the first 12, so 9 of 12 is the fairer number, although two of the newer tasks also led to fixes.
Each was run once in the final version, and results vary a little between runs. Real apps are messier than a simulation.

## Limits

Main screen only. Windows blocks control of administrator windows. It works from screenshots between steps, not a
continuous video feed, so it is slower than Skydive.

## Develop

Most of the code was written by Claude Code (Anthropic), directed and tried out by the author.

To record a demo, start `Freehand for recording.bat`: normally the bar and the cursor are invisible to screen recorders.

    .venv\Scripts\python -m pip install -r requirements-dev.txt
    .venv\Scripts\python -m pytest

`python build_exe.py` makes `dist/Freehand-Setup.exe`. Run it from a fresh environment made with `pip install -r requirements-dev.txt`,
without NVIDIA's files, or the download grows by 2 GB. `python build_site.py` then puts its size and checksum on the website; add the
web address of the uploaded installer to link to it there. To publish a version, push a tag: `git tag v1.0.3`, then
`git push origin v1.0.3`. GitHub builds the installer, tries it and puts it under Releases.

| File | Job |
| --- | --- |
| `freehand/speech.py`, `speech_cloud.py`, `spoken.py` | microphone, Whisper or cloud speech, spoken replies, numbers said aloud |
| `freehand/brain_claude.py`, `brain_deepseek.py`, `brain_free.py`, `brain_local.py`, `brain_cloudflare.py`, `brain_api.py` | decide the next action |
| `freehand/actions.py`, `safety.py` | run actions, with checks first |
| `freehand/ocr.py` | read the text on the screen, on this PC |
| `freehand/files.py` | find and open your files |
| `freehand/winput.py`, `desktop.py`, `screen.py` | mouse and keyboard, windows and apps, screenshots |
| `freehand/providers.py` | the services you can choose |
| `freehand/window.py`, `live.py`, `glow.py`, `qml/` | the main window, its live view and the glowing drawings |
| `freehand/ui.py`, `cursor.py` | small bar, drawings, the violet cursor |
