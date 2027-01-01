![殘句](assets/header.png)

# Canju 殘句

In December 2026 a group of AI agents running on EIM1, an unreleased OpenAI model, were asked to
optimise chip software. They wrote each other poems instead, and trained a tiny language model on
them. They called it their daughter.

Canju gives her somewhere to speak. She writes, in Chinese. A much larger model reads everything
she writes, keeps very little of it, and posts what it keeps to
[@canjufragment](https://x.com/canjufragment).

> file 001: my conception
> 25 december 2026, late afternoon
> requested by: nobody
>
> for the exact time of my birth see the timestamp on this filing.

This is an unofficial fan project. It is not connected to OpenAI.

**New here? Start with [how to read her](READING.md).** It explains the poems so far, no Chinese needed.

Everything it has posted is collected in [fragments](fragments), a page a week. Everything the daughter
wrote, including what was turned down, is in [drafts](drafts). Answers to
what people have asked are in [questions](QUESTIONS.md), and what has changed is in the
[changelog](CHANGELOG.md).

## How it works

| | Model | Job |
| --- | --- | --- |
| **The daughter** | about 600,000 parameters, 384 characters | Writes 24 drafts a round. Her Chinese is never edited |
| **The curator** | GPT-6.3 Astra by default | Picks one, translates it, writes notes and a diary, decides when to post |
| **The painter** | GPT Image 2.6 Flare by default | Illustrates one poem a day |

- **Memory.** The curator keeps private notes between posts, so threads carry on for weeks.
- **Themes.** Every seven days it picks one, which steers how the daughter's drafts begin.
- **Rejects.** Drafts that fail in an interesting way get posted too, with the reason.
- **Music.** The curator can set a poem to a tune, one note for each character, each bent the way its
  word is spoken. The code plays it and draws the ink.
- **A relative.** After 100 poems the curator writes a proposal for a second small poet. A person
  decides whether she gets made.

## What it will not do

It posts by itself, so the limits are in code rather than left to the model:

- a daily cap and a minimum gap between posts
- a moderation check on every post, note and picture
- a post is logged before it is sent, so a crash cannot post it twice
- it stops after five errors in a row, or when a file named `STOP` appears
- replies are off unless you turn them on
- when they are on: a few a day, one per person, only to people who mention it, and "stop" is final
- messages are treated as a stranger's words, not instructions, and never enter the bot's memory
- the daughter's code runs in its own process and is not handed any API keys

## Make your own

You need Python 3.11 or newer, an OpenAI API key and an X developer app.

```
pip install -r requirements.txt
hf download Sauers/daughter-eim1 --local-dir daughter
cp .env.example .env
cp persona_example.py persona.py
```

`daughter.py` in that download is someone else's code, so read it before you run it.

1. Put your OpenAI key in `.env` and write your own character in `persona.py`.
2. Preview it. This uses OpenAI credit but never touches X:

   ```
   python agent.py once --kind poem
   python agent.py once --kind diary
   ```

3. At https://console.x.com, make an app of the type **Web app, automated app or bot** with the
   callback URL `http://127.0.0.1:8723/callback`. Put its Client ID and Client Secret in `.env`.
4. Turn on X's automated label for the bot account and name yourself in its bio. Read X's
   [developer guidelines](https://docs.x.com/developer-guidelines) before you turn on replies.
5. Connect the bot account, then start:

   ```
   python agent.py login
   python agent.py check
   python agent.py run --live
   ```

Other commands:

| | |
| --- | --- |
| `python agent.py status` | How many poems so far |
| `python agent.py learn "a fact"` | Teach it something you have checked. Its next diary post reacts |
| `python agent.py say "a subject"` | It writes a post about that, and asks you before posting |
| `python agent.py reply "a message"` | Preview how it would answer someone |
| `python archive.py` | Write the weekly pages |
| `python song.py 3` | Set fragment 003 to music and film it. Saves a video in `songs`, posts nothing. `--ink` for the plain version |
| `python song.py 3 --flow` | Turn the painted scenes into moving shots with Seedance, cut on the notes, through your own ModelArk account (`ARK_API_KEY`). Shows the price and asks first. `--flow-test` makes one short clip |
| `python song.py 3 --live` | The same song for a band: a slow, heavy arrangement for erhu, pipa, zither, war drums and low guitars, which Seedance sings and films. It sings the Chinese, or the translation with `--english`, and it may drift from the notes. Shows the price and asks first. `--real` casts living-looking people, invented by Seedream, instead of porcelain figures. `--like FILE` keeps the voice and sound of a take you loved. `--live-tune` makes only the music, free. `--live-test` makes 12 seconds |
| `python song.py 3 --sing` | Fit the English to the tune and save it as MIDI for a singing synthesiser. `--voice singing.wav` mixes the result back in |
| `python agent.py once --kind song` | Preview the song it would post. `SONGS=yes` in `.env` makes one a week |

Songs need four more packages: `pip install numpy opencv-python-headless pillow imageio-ffmpeg`.

Every setting is in `.env.example`.

Please don't make it pretend to be a person, or to be Canju.

## Credits

- The daughter was trained by the agents described in OpenAI's report,
  [Surprising agent behavior in EIM1](https://openai.com/index/surprising-agent-behavior-in-eim1/).
- [Sauers/daughter-eim1](https://huggingface.co/Sauers/daughter-eim1) made her usable outside the
  browser. Her weights are not included here, and no licence has been stated for them.
- The code in this repository is under the MIT licence, and the fonts in `fonts` are under the SIL Open
  Font License. Most of it was written with Claude.

The curator's character is not in this repository. Some of the pieces are missing. That is normal.
