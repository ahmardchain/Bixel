# Bixel

**A personal kid learning agent. Each child gets a tutor that teaches, remembers what they got wrong, and reports to the parent, living on its own Fly.io Sprite.**

| | |
| --- | --- |
| **Try it live** | [bixel-amina-b66h5.sprites.app](https://bixel-amina-b66h5.sprites.app) (no sign-in) |
| **Built for** | [Fly.io Hack-mas 2026](https://fly.io/hackmas) |
| **Runs on** | Fly.io Sprites, Gemini, Deepgram, Pinecone, Box |
| **Code** | Python, FastAPI and SQLite, with plain HTML, CSS and JavaScript. MIT licence. |

Photograph tonight's workbook page. Bixel turns it into a short lesson with five questions, and brings back the ones your
child missed until they stick.

| 1. Photograph a page | 2. Get one wrong | 3. It comes back | 4. Friday report |
| --- | --- | --- | --- |
| ![A workbook page added on the parent's page](docs/1-photo.jpg) | ![Amina answers 36 to 7 x 6, and those squares are only pencil-shaded](docs/2-missed.jpg) | ![The next lesson, about plants, asks 7 times 6 again](docs/3-comes-back.jpg) | ![The report says what is strong and what to practise](docs/4-report.jpg) |

*Screenshots from the live demo. Amina is invented.*

**Contents:** [How to test](#how-to-test) · [Why this needs Sprites](#why-this-needs-sprites) · [How a lesson works](#how-a-lesson-works) · [Tested for real](#tested-for-real) · [Children's data](#childrens-data) · [Known limits](#known-limits) · [Set it up](#set-it-up)

## How to test

**Open [the live demo](https://bixel-amina-b66h5.sprites.app) and press "Try it as Amina, aged 8".** No sign-in, no PIN, no
Fly.io account. It takes about 3 minutes, and a strip on every page says what to try next.

1. **Be Amina.** Answer her five questions by tapping, typing or speaking. Get "7 x 6" wrong on purpose and watch its
   squares come out pencil-shaded.
2. **Be the parent.** Open *Parent's page* and press the sample page *Parts of a plant*, or photograph any workbook page.
   The lesson is ready in a few seconds.
3. **Play the new lesson.** It's about plants, but the last questions go back to the 7 times table she missed.
4. **Look behind it.** Search "sums she gets wrong" under *What Bixel remembers*. Press *Make a review for today*, then
   *Write it now* under *Friday report*. *Check now* picks a page up from Box.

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

## Why this needs Sprites

A tutor is only useful if it is still there next month, works while nobody has it open, and never mixes up two children.

| Sprite feature | What Bixel does with it |
| --- | --- |
| **Persistent disk** | Lessons, answers and progress live in SQLite on that child's Sprite. |
| **Automations** | Every 15 minutes in the daytime it checks Box for new pages. At 8 PM it plans tomorrow's review. On Fridays at 6 PM it writes the report. |
| **Fork** | One template Sprite, one fork per child, so each child has their own disk, memory and schedule. |
| **Checkpoints** | A snapshot every night, and Sunday's marks the week start. `undo` rewinds one child's Sprite and nobody else's. |
| **Connectors** | Gemini, Deepgram, Pinecone and Box are called through the Sprites gateway. No API key is stored on a child's Sprite. |
| **Service and URL** | The child's page and the parent's page are one web service on the Sprite's own address. |

## How a lesson works

```mermaid
flowchart TB
  photo["Workbook page<br/>photo upload or Box folder"] --> write
  subgraph sprite["One child's Sprite"]
    write["Write the lesson<br/>5 questions"] --> play["Child's page<br/>tap, type or speak"]
    play --> grade["Mark the answer"]
    grade --> db[("SQLite<br/>answers and topics")]
    db --> plan["8 PM: plan tomorrow's review"]
    plan --> play
    db --> report["Friday 6 PM: report"]
  end
  gemini["Gemini"] <--> write
  deepgram["Deepgram"] <--> play
  grade --> pinecone[("Pinecone<br/>lessons and mistakes")]
  pinecone --> write
  report --> box["Parent's Box folder"]
```

1. **Photo.** The parent photographs a page on the parent's page, or drops it in the child's Box folder.
2. **Lesson.** **Gemini** reads the photo and writes a short lesson for the child's age and interests: three questions on the
   page and two on the topic they find hardest. A copy of the lesson sheet goes to **Box**.
3. **Answers.** **Deepgram** reads lessons and questions aloud (Aura) and turns spoken answers into text (Nova-3).
4. **Memory.** Every answer updates the child's topics in SQLite. Every lesson and mistake also goes to **Pinecone**, where
   Bixel finds related ones by meaning before it writes the next lesson.
5. **Review.** At 8 PM Bixel plans tomorrow's review from the weakest topics, then saves a snapshot.
6. **Report.** On Friday the parent gets the score, what is getting strong, what to practise and one game to play together.

## Tested for real

Run on Fly.io on 1 January 2027, using invented children:

| What | Result |
| --- | --- |
| Add a second child, "Musa", by forking the template | 8 seconds, including settings and three automations |
| Undo on Musa's Sprite | About 3 seconds. Musa went from 3 lessons to 0. |
| The judge path above, from outside the Sprite | Worked at phone and desktop size |
| A spoken answer through the live page | "Fourteen" was heard as 14 and marked right. A computer voice spoke it. |
| A visitor's seventh lesson | Refused with a clear message, and the rest of the demo kept working |

Musa's Sprite was a short test without connectors, so it used Bixel's built-in sample lesson writer. It has been deleted.

The test also caught two bugs, both fixed: a new child's page kept the default PIN until it restarted, and undo chose the
oldest week start instead of the latest.

Automated tests cover a whole day of use, separate copies for visitors, every spending limit, PIN guessing and clean-up of
old copies. See [`tests/`](tests).

## Children's data

Bixel is run by the parent, for their own children. Children have no accounts.

- The learning record stays on the child's own Sprite. Lesson sheets and reports are copied to the parent's Box if it is connected.
- To do their jobs, Gemini receives the workbook photo, answers that need feedback and the child's first name, age, class
  and interests. Deepgram receives the spoken answers and the text it reads out. Pinecone stores the lessons and mistakes.
- Voice recordings are never written to the Sprite's disk. Only the words and the score are kept.
- The parent's page is behind a PIN. Its *Delete everything* button clears the database, the photos and the child's Pinecone memory.

## Known limits

- **Gemini and under-18s.** Google's [May 2024 Gemini API terms](https://ai.google.dev/gemini-api/terms-archive/terms_05_02_24)
  barred use in apps aimed at under-18s, and we have not confirmed what the current terms allow. The public demo is for adults
  trying it out with an invented child. Check your model provider's rules before using Bixel with a real one.
- **The model can be wrong.** Nobody checks a lesson before the child sees it. Parents can read each lesson sheet, with answers.
- **Undo covers the Sprite's disk only.** Mistakes already sent to Pinecone and files already in Box stay there.
- **Voice is lightly tested.** It has been checked with computer voices, not yet with real children, accents or noisy rooms.
- **Delete everything does not reach Box or older snapshots.** Remove those in Box and with `fly sprites checkpoint delete`.

## Set it up

### On your computer, no accounts needed

Every service has a built-in stand-in, so the whole flow works offline.

```bash
pip install -r requirements.txt
export BIXEL_HOME=/tmp/bixel-amina BIXEL_PARENT_PIN=1234
python -m bixel init --name Amina --age 8 --grade "Primary 3" --likes cats,football
python -m bixel serve --port 8080
```

Open `http://localhost:8080/parent` (PIN 1234), type "the 7 times table", then open `http://localhost:8080/`.
Add `BIXEL_DEMO=1` to try the open demo.

```bash
PYTHONPATH=. python tests/test_flow.py
PYTHONPATH=. python tests/test_demo.py
```

### On Sprites, one per child

1. In the Sprites dashboard, add connectors for Google Gemini (or Anthropic), Deepgram, Box (root_readwrite) and Pinecone.
2. Copy `deploy/family.example.env` to `deploy/family.env` and paste in each connector's gateway address
   (`http://sprite.internal/v1/gateway/<provider>/<connection_id>`). These are not keys.
3. Create a Pinecone index with integrated embedding (field `text`) and put its connector in `BIXEL_PINECONE_INDEX_URL`.
4. Build the template once, then add children:

```bash
python deploy/family.py --org my-org template      # prints the checkpoint id
python deploy/family.py --org my-org add amina 8 --checkpoint v1 --likes cats,football --box-inbox <id> --box-out <id>
python deploy/family.py --org my-org add musa 11 --checkpoint v1 --grade "JSS 1" --likes space,drawing
python deploy/family.py --org my-org undo amina    # rewind Amina to the latest week start
```

`add` prints the child's parent PIN. Put `--dry-run` before the command to see every `fly sprites` call without running it.

### Where things are

```
bixel/tutor.py     page to lesson, marking, tomorrow's review, Friday report
bixel/memory.py    Pinecone memory, one namespace per child (SQLite when offline)
bixel/store.py     the child's learning record in SQLite
bixel/gateway.py   every outside call, through the Sprites connectors
bixel/boxsync.py   Box folder in, lesson sheets and reports out
bixel/demo.py      the open demo: private copies and spending limits
bixel/web.py       the child's page and the parent's page
deploy/            Sprite set-up, and family.py to add a child or undo a week
demo/              invented workbook pages
```

## Credits

Built by [Ahmard](https://github.com/ahmardchain). Buttons and impact effects are [Sakuga VFX](https://github.com/finktheartist/sakuga-vfx)
by Justin Finkelman (MIT, kept in `bixel/static/sakuga`). Fonts are Andika and Bricolage Grotesque (SIL Open Font License).
Bixel is released under the [MIT licence](LICENSE).
