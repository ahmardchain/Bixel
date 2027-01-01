# Bixel

**A personal tutor for each of your kids that remembers every lesson, living on its own Sprite.**

## How to test

**Open [bixel-amina-b66h5.sprites.app](https://bixel-amina-b66h5.sprites.app) and press "Try it as Amina, aged 8".**
No sign-in, no PIN, no Fly.io account. It takes about 3 minutes, and a strip on every page says what to try next.

1. **Be Amina.** Answer her five questions by tapping, typing or speaking. Get "7 x 6" wrong on purpose and watch its
   squares come out pencil-shaded. "Read it to me" is Deepgram's voice, and "Say it" is Deepgram listening.
2. **Be the parent.** Open *Parent's page* and press the sample page *Parts of a plant*, or photograph any workbook page.
   Gemini reads the photo and writes a lesson in a few seconds.
3. **Play the new lesson.** It's about plants, but the last questions go back to the 7 times table she missed. That is the
   point of Bixel: yesterday's mistakes come back until they stick.
4. **Look behind it.** Under *What Bixel remembers*, search "sums she gets wrong" (Pinecone, by meaning). Press
   *Make a review for today* and, under *Friday report*, *Write it now*. *Check now* picks a page up from Box. The last
   panel lists what this Sprite has done by itself (pages found in Box, nightly checkpoints, Friday reports).

Every visitor gets a separate copy with its own database and its own Pinecone namespace, so you can press anything,
including *Delete everything*. To start again, clear the site's cookies or use a private window.

<details><summary>What stops a public page from spending all the credit</summary>

Every paid call passes one counter first (`bixel/demo.py`). When a limit is reached, the page says so and what is already
there keeps working.

| | One visitor | Everyone, per day | Everyone, ever |
| --- | --- | --- | --- |
| Lessons and reviews written (Gemini) | 6 | 60 | 400 |
| Feedback on wrong answers, report notes (Gemini) | 25 | 400 | 3,000 |
| Characters read aloud (Deepgram) | 8,000 | 40,000 | 200,000 |
| Spoken answers, up to 10 seconds each (Deepgram) | 20 | 200 | 1,500 |

At list prices that is $3 a day at the very most, and $14 in total. There is also a limit per network
address, the voice only reads Bixel's own lessons, and each line is paid for once and then replayed from disk.
Visitors can't reach the Sprite's own child, write to the parent's Box, or see each other. Tests: `tests/test_demo.py`.

</details>

## What it does

Snap a photo of tonight's workbook page. Bixel reads it, teaches it back at your child's
level, quizzes them out loud after school, and remembers every slip. Tomorrow's lesson
quietly brings the slip back until it sticks. On Friday you get a short report.

Each child has their own Sprite, forked from one template. Their own disk, their own memory,
their own schedule, their own snapshots. One homeschooling parent we read about runs this
kind of setup today on five Mac minis. Bixel does it with one Sprite per child that sleeps
when nobody is learning.

Built for Fly.io Hack-mas 2026.

## Why it needs a Sprite

| Sprite feature | What Bixel does with it |
| --- | --- |
| Fork a checkpoint | `bixel-template` is checkpointed once; every child is a fork of it. A new child takes one command. |
| Its own disk | Each child's lessons, answers and memory live in SQLite on *their* Sprite. One child's data can't leak into another's prompts. |
| Automations | Every 15 min: check the Box inbox. Every evening: plan tomorrow's review and snapshot. Friday: write the report. The Sprite sleeps in between. |
| Checkpoints | A snapshot every night, and Sunday's is the week start. "Undo this week" rewinds one child's Sprite, nobody else's. |
| Connectors | Anthropic, Deepgram, Box and Pinecone are all called through the Sprites gateway. No API key is ever on a child's Sprite. |
| Services | The child's page and the parent's page are the Sprite's `http` service on its own URL. |

## How a day goes

1. **Evening.** A parent photographs the workbook page (on the parent page, or by dropping it in the child's Box folder).
2. Bixel reads the page and writes a one-screen lesson plus 5 questions: 3 on today's page, 2 on the child's weakest topic.
3. **After school.** The child opens their page. Bixel reads the lesson aloud (Deepgram voice). The child answers by typing, tapping or speaking.
4. Spoken answers are transcribed and the recording is dropped immediately. Only the words and the score are kept.
5. Every answer updates the child's topics; every mistake goes into their memory (Pinecone namespace per child).
6. **8 PM.** The nightly automation plans a warm-up review of the slips for tomorrow and checkpoints the Sprite.
7. **Friday.** A short report: lessons, score, what's getting strong, what to practise, and one activity to do together. A copy goes to Box.

## Sponsors used

- **Box**: the parent's photo inbox and the lesson sheets and reports coming back.
- **Pinecone**: one namespace per child; every lesson and mistake is searchable by meaning, so new lessons build on old slips.
- **Deepgram**: reads lessons and questions aloud (Aura) and hears spoken answers (Nova).
- Anthropic or Google Gemini (through the Sprites connector) reads the page and writes the lessons.

## Children's data

Bixel is run by the parent, for their own children. Children have no accounts.

- Data stays on the child's own Sprite (and in the parent's Box folder, if connected).
- Voice recordings are never written to disk; they're transcribed in memory and dropped.
- The parent page is behind a PIN, and it has a "delete everything" button that wipes the database and the child's memory namespace.
- The demo uses invented children ("Amina, 8" and "Musa, 11") and invented workbook pages.

## Run it on your computer (no accounts needed)

Every service falls back to a mock, so the whole flow works offline:

```bash
pip install -r requirements.txt
export BIXEL_HOME=/tmp/bixel-amina BIXEL_PARENT_PIN=1234
python -m bixel init --name Amina --age 8 --grade "Primary 3" --likes cats,football
python -m bixel serve --port 8080
# open http://localhost:8080/parent (PIN 1234), type "the 7 times table", then open http://localhost:8080/
```

To try the open demo locally, add `BIXEL_DEMO=1`.

Tests: `PYTHONPATH=. python tests/test_flow.py` and `PYTHONPATH=. python tests/test_demo.py`

## Put it on Sprites

1. In the Sprites dashboard, add connectors for Anthropic (or Google Gemini), Deepgram, Box (root_readwrite) and Pinecone.
   Copy `deploy/family.example.env` to `deploy/family.env` and paste each connector's gateway base
   (`http://sprite.internal/v1/gateway/<provider>/<connection_id>`). These are not keys.
2. Create a Pinecone index with integrated embedding (field `text`) and use its host connector for `BIXEL_PINECONE_INDEX_URL`.
3. Build the template and add children:

```bash
python deploy/family.py --org my-org template                 # prints the checkpoint id
python deploy/family.py --org my-org add amina 8 --checkpoint v1 --likes cats,football --box-inbox <id> --box-out <id>
python deploy/family.py --org my-org add musa 11 --checkpoint v1 --grade "JSS 1" --likes space,drawing
python deploy/family.py --org my-org undo amina               # rewind Amina's week only
```

`--dry-run` prints every `fly sprites` command without running it.

## Layout

```
bixel/tutor.py     page -> lesson + quiz, grading, tomorrow's review, Friday report
bixel/memory.py    Pinecone namespace per child (SQLite fallback)
bixel/store.py     the child's learning record (SQLite on the Sprite)
bixel/gateway.py   every outside call, through Sprites connectors
bixel/boxsync.py   Box inbox and lesson sheets
bixel/web.py       child page and parent page
deploy/            template bootstrap, run wrapper, family.py (fork per child, automations, undo)
```

## License

MIT, see LICENSE.

## Credits

Buttons and impact effects are [Sakuga VFX](https://github.com/finktheartist/sakuga-vfx) by Justin Finkelman (MIT, kept in `bixel/static/sakuga`). Fonts are Andika and Bricolage Grotesque (SIL Open Font License).
