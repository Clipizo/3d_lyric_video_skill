---
name: 3d-lyric-video
description: Makes a 3D lyric video for a song in DaVinci Resolve with the free Textizo3D plugin. The words are metal letters in a dark hall, one camera flies from word to word through the letters, every word lights up on the frame it is sung, and the camera pushes in on every kick. With a picture of another look (plaster, plastic, paper, gold ...) it builds the film in that look. Use it whenever someone wants a lyric video, words flying in 3D, text synced to a song's beat and lyrics, a music video made of text, or mentions Textizo3D or TextizoFX together with a song.
---

# 3D lyric video

You can't hear the song, so you measure it. The scripts here do the measuring, plan the camera and build the whole Fusion composition. Your part is to check the measurements, decide what each line of the song looks like, look at real frames, and fix what isn't good yet.

Work through the six steps below in order. Do everything yourself and don't stop halfway: the person gets a finished, rendered film.

**First look at the picture `reference/look.jpg`.** If it shows nine frames of metal words in a dark hall, that is this skill's own look: go on as written. If it shows anything else, or if there is another picture called `look` (`.png`, `.jpg`, `.webp`) beside it or next to the song, the person wants the film to look like that picture: read "Another look" below before step 2.

## What makes it look expensive

Keep to these rules, also when you change something by hand later.

- The words are objects in one 3D space, and one camera flies from word to word. No cuts, no 2D zooms, no flat coloured background.
- The letters are plain metal in a dark hall with a glossy floor. All colour comes from light, one colour at a time. No glow, no flares, no rainbow.
- Every word already stands in the dark and lights up exactly on its frame. Words don't pop, slide or fade in.
- A word's frame is where its **vowel** starts. That is the part singers put on the beat. A word that is 3 frames late looks wrong to everybody.
- The camera moves for a reason: closer on every kick, away to the next line in time to land on its big word.
- Quiet parts stay quiet. The verse is thin white words in the dark, so that the chorus can hit.
- In a chorus the last word of each line is the big one. The camera leaves through a hole in it.
- Light and camera do what the line says: fire burns, "higher" climbs, "stop" freezes. A few of these in a chorus are enough.

With another look, the picture decides about the material, the colours and the room. One space, one camera, no cuts, every word on its frame: that stays.

## 0. What you need

- The **song**, its **drums alone**, its **voice alone** and the **lyrics** as a text file with one line per sung line. The drums and the voice come from a stem splitter (vocal remover); the website the song was made on often has one. Without them, ask for them: nothing below works on the full mix.
- **DaVinci Resolve** with **Textizo3D** 1.5.4 or newer (free, clipizo.com/textizo3d). With TextizoFX 1.5.8 or newer (free, clipizo.com/textizofx) the title gets nicer letters, but it isn't needed.
- **Python 3** with `python -m pip install numpy pillow onnxruntime`, and **ffmpeg** (or `python -m pip install imageio-ffmpeg`). On a Mac the command is `python3`.

Check these first, and install the Python packages yourself. With DaVinci Resolve **Studio** you can do everything by script (step 4 says how). The scripts are tested with Resolve 21.2; in an older version they take other ways where they have to. The free Resolve takes no scripts from outside: there the person pastes the composition by hand, which is two minutes of work. Tell them so at the beginning.

Put your files in a folder `work` next to the song. Below, `<skill>` is this skill's folder, and `work/...` is meant from the song's folder: run the commands there, or write full paths.

## 1. Measure the song

```
python <skill>/scripts/measure.py song <the song's folder>
```

It lines the drums and the voice up with the song, finds every kick and clap, and sets every word on the start of its vowel. It writes `work/times.json`, pictures of the voice (`words-1.png` ...) and of the drums (`drums-1.png` ...), and prints one row per lyric line. If the lyrics lie in another folder, add `--lyrics <file>`. The first run downloads a 95 MB speech model. On a slow line let it run in the background; if it breaks off, run the same command again and it goes on where it stopped.

**A song that isn't in English:** the speech model only knows English spelling. Before you measure, write behind every line of `lyrics.txt` how it sounds to an English reader, word for word: `Свет в ночи | svet v nochi`. The film shows the left side. Languages without spaces need one between the words. Check these marks more closely than English ones.

Now check it, because everything else hangs on these numbers:

- **Look at every `words` picture** for the part you will use. Dark is loud. A red mark belongs where a word's dark stripes begin, not in the middle of them and not in the noise before them. Orange with a `?` means the tool isn't sure. A `c`, `k`, `t`, `p`, `s` or `f` is a grey cloud before the stripes; the mark goes after it.
- **Long notes** are the hard part: the speech model often hears a word only at the end of a note, or not at all. The tool then puts the word on the strongest start of a note nearby and marks it orange. Check that it is the right one: the stripes begin there, or they change their height or their pattern there. If it found none, the mark stands somewhere in the long note, and you move it to where the stripes change.
- For a doubtful word, look closer: `python <skill>/scripts/measure.py zoom work/times.json <first frame> <last frame> work/zoom.png`. The vowel starts where the blue and green levels jump up. After an L, R, W, M or N they jump twice; the second one, about 0.1 to 0.15 seconds later, is the vowel. When such a word runs straight on from the one before it ("down low"), there is only one jump, and that is the vowel.
- **NOT CLEAR** on a line, or three words in a row only 3 frames apart, has two usual reasons. Either the line is whispered, shouted or full of effects: then the picture shows a dark patch for every syllable, the lyrics are right, and you only check the marks. Or the lyrics don't match what is sung (a repeated word, a line left out, an "oh yeah"): then there are more or fewer patches than syllables. Only in that case correct `lyrics.txt` to what is really sung and measure again.
- **Look at the `drums` pictures.** Blue is the low end: every steep rise is a kick. Green is the crack: claps and snares. If one is missing in a steady row, add it; if hi-hats were taken for claps, take them out. A drum fill counts as claps too, and the hall flashes on every one of them: keep it where the song explodes, otherwise keep only its first and its last hit.

Correct wrong frames in `work/times.json` by hand. Most words are right within a frame or two, so don't measure everything again.

## 2. Choose the part and write the song file

25 to 40 seconds make a good film: a verse, the build-up and the first chorus. The contrast between them is what makes it work. Use what the person asks for if they named a part. For a whole song see the end of this file.

```
python <skill>/scripts/measure.py draft work/times.json --lines 1-11 --title "SONG NAME" --out work/song.json
```

`--lines` are the numbers in the report. The draft starts early enough for the title and ends after the last drum hit that belongs to the last line, or when its long last note is over. It stages the lines too: verses dark, long lines cut where the singer breathes, a countdown in big digits. Read it through: `start` must not cut into a sung word, `end` must come before the singer breathes in for the next line, and every cut line must still make sense when you read it. The cuts come from the pauses only, so move words between two lines where the meaning asks for it.

Then direct the film. This is where a good film is made, so go line by line and ask what the words want.

```json
{"words": [["EMPTY", 83], ["ROAD", 95], ["TONIGHT", 112]], "mood": "dark", "big": false},
{"words": [["3", 195], ["2", 215], ["1", 235]], "each": true},
{"words": [["PAINT", 255], ["THE", 262], ["SKY", 268], ["RED", 279]], "look": "red"},
{"words": [["CLIMB", 346], ["TO", 353], ["THE", 358], ["TOP", 369]], "act": "tower"},
{"words": [["WAIT!", 435, "heavy"], ["FEEL", 452], ["THAT", 467]], "look": "ice", "act": "freeze"}
```

| Field | What it does |
|---|---|
| `mood` | `"dark"`: thin white words in the dark, for a verse. Left out: the lit hall. |
| `big` | The big word at the end of the flight. Left out: the last word. `"SKY"`: that one. `false`: none, for a verse. |
| `each` | `true`: every word is a big one of its own. For a countdown or a chant. Write numbers as digits. |
| `look` | The light: `steel` (white, the default), `fire`, `gold`, `ice` (pale blue), `dim` (one warm lamp), `red`, `blue` (deep blue), `green`, `violet` or any `"#RRGGBB"`. |
| `act` | What happens, see below. |
| `exit` | How the camera leaves the big word: `hole` (through a letter, the default), `over` it or `beside` it. |
| `scale` | The big word's size, 1 as planned. |
| `"heavy"` | As a word's third value: a small word that hits hard ("WAIT!"). |

| `act` | What happens | For words like |
|---|---|---|
| `tower` | The camera climbs a tower of the same word. | higher, up, rise, sky |
| `fall` | The word drops from above and lands on its frame. | drop, fall, down, heavy |
| `shatter` | The letters fly apart on the next drum hit. | break, pieces, crash, broken |
| `freeze` | The camera stands still while the line is sung, until the next kick. | stop, freeze, wait, hold |
| `sink` | The words hang lower and lower and the camera sinks past them. | low, down, deep, under |

- **Verse lines:** `"mood": "dark", "big": false`. Three or four words in the picture read best.
- **The build-up:** a countdown or a repeated word gets `"each": true`.
- **Chorus lines:** one line, one big word. If the important word isn't the last one, name it with `big`, or end the line there and start a new one.
- **Looks:** choose them from the meaning: fire, sun and heat are `fire`, money and light are `gold`, cold and water are `ice`, night and love can be `dim` or `violet`. Leave about half of the chorus lines `steel`: a colour only counts next to white.
- **Acts:** `tower`, `fall` and `shatter` happen to the line's big word, so a word that should fall or break must be the big one. "Drop! Here we go" becomes two lines. Use an act where the words ask for it, and never the same one on two lines in a row.

## 3. Plan and build

```
python <skill>/scripts/textizo3d_flight.py plan  work/song.json
python <skill>/scripts/textizo3d_flight.py build work/song.json work/song.setting --overwrite
```

The report says for how many frames each word can be read, and marks what needs a look:

- **short:** fine for an "a" or "the" that is sung fast. A word that matters needs a line of its own, or `"big": false` on its line.
- **CUT** or **behind ...:** give the big word before it `"exit": "over"` or a smaller `scale`.
- **the camera has only ... frames:** two lines follow each other too fast. Join them, or set `"big": false` on the first.
- many kicks after the last word on which the camera hardly moves: let the film end earlier.

Change `song.json` until only things are left that you can accept, and say which ones those are.

## 4. Put it into Resolve

With Resolve Studio running:

```
python <skill>/scripts/in_resolve.py make work/song.json work/song.setting <the song> --name "SONG NAME"
```

It saves the project that is open in Resolve and switches to the song's own project, "3D lyric video - SONG NAME" (another one with `--project`). There it makes a timeline with the right size and frame rate, one Fusion clip exactly as long as the film, and the song under it from the right frame, with a short fade at both ends. Then it pastes the composition and connects it. An MP3 is turned into a WAV next to `song.json` first, because Resolve and the measuring tool cut an MP3's beginning differently. Resolve doesn't answer while it pastes: 10 to 60 seconds, in 4K up to two minutes.

- **It can't connect:** in Resolve, Preferences > System > General > "External scripting using" has to be on Local. Ask the person to set it and to restart Resolve. If Resolve's own MCP server is connected, run the same script with its tool `run_script_unsafe`; the top of `in_resolve.py` shows the three lines. Use full paths and a timeout of 300.
- **Free Resolve:** `python <skill>/scripts/in_resolve.py copy work/song.setting` puts it on the clipboard. Then tell the person: make a new project and set the song file's frame rate and size in its Project Settings first; make a timeline; put Effects > Fusion Composition on it and set its length to the film's number of frames; lay the song under it, cut so that it starts at the `start` frame; open the Fusion page, click an empty place among the nodes, paste, and connect the node `Grain` (or `Title`, the last one) to `MediaOut1`.

Every time you change `song.json`, build again and run `make` again. It makes a new timeline each time ("SONG NAME 2").

## 5. Look at real frames before you render

```
python <skill>/scripts/in_resolve.py look work/song.json work/frames.png
```

It exports the title, every big word just after its light goes on, the small words and some flights in one picture (about a second a frame). Add song frame numbers to see others. Look at the picture as a viewer would. `<skill>/reference/look.jpg` shows nine frames of a finished film: yours should look as good. (With another look, put your frames next to the person's picture instead.) Then ask:

- Can I read the big word at once, and is it whole in the picture?
- Does the light fit what the line says? Do two lines next to each other look different enough?
- Is the verse calm and dark, and does the chorus feel bigger?
- Does the title look right and is it gone before the first word?

Fix what isn't good in `song.json` and go back to step 3. One round is normal.

## 6. Render and check

```
python <skill>/scripts/in_resolve.py render <the song's folder> "SONG NAME"
python <skill>/scripts/in_resolve.py wait 90
python <skill>/scripts/check.py <the film> work/song.json <the song> work/check
```

Rendering takes one to one and a half seconds a frame, so 15 to 25 minutes for 30 seconds of film: the motion blur is drawn many times over. Ask with `wait` until it says that it is complete. Until then Resolve can't build, look or render anything else. The film is a `.mov` with H.264 picture, ready to upload.

`check.py` measures whether the song lies right under the film and whether every word lights up on its frame in `song.json`, and it writes two sheets, `words.jpg` and `flights.jpg`. Look at both. When it names a word, look at that word on the sheet first: it can be a neighbour's light.

Then tell the person where the film is, what the project and the timeline are called, what you decided for the lines, anything that isn't perfect, and how to change it.

## Another look

The song file has a field for it, `"world"`. The words, their frames and the camera's flight stay the same, but the room, the letters and the light are the picture's. Write it next to `"title"`:

```json
"font": "Inter Black",
"world": {"background": "#D09E74", "letters": "#EEE6DA", "material": "matte", "light": "warm hard left", "ground": "wall"}
```

| Key | What it says | Left out |
|---|---|---|
| `background` | The room's colour. Two colours, `["#3E8FD8", "#F2F3F5"]`, are a wall and a floor. | It is needed. |
| `letters` | The colour of the letters' fronts. | It is needed. |
| `sides` | The colour of their sides where the light falls on them, if it is a different one. The tool shades them by itself. | Like the fronts. |
| `material` | `matte` (plaster, paper, clay), `glossy` (plastic, lacquer) or `metal` (gold, chrome). | `matte` |
| `light` | One word or more: `warm` or `cool`; `hard` (sharp) or `soft` (blurred) shadows; the side the light comes from, `left` or `right` (the shadows fall to the other side). | White, in between, from the left. |
| `ground` | Where the shadows fall: on a `wall` close behind the words, on the `floor` they stand on, or on a floor that also mirrors them (`mirror`). `none`: no shadows. | `wall` |
| `waiting` | The colour of a word before it is sung. | The background's: it waits like a relief in the wall. |
| `pillars` | `true` or a colour: the hall's two rows of pillars. | None. |

1. **Read the picture** at full size: material, colours, background, where the light comes from, how hard the shadows are and what they fall on, what kind of font it is. Measure the colours, don't guess them: `Image.open(path).convert("RGB").getpixel((x, y))` with Pillow, in the middle of a big letter's front and on the plain background, away from shadows and highlights, a few pixels each time and not one. In a picture without letters, such as a photo or an album cover, take the main colour for the background and the strongest other one for the letters.
2. **Write the field**, and choose the nearest `"font"` (see "Letters" below). Leave `look` off the lines: here it paints the big word in another colour, which only fits a picture with more than one letter colour. The other fields of a line (`mood`, `act`, `big` ...) stay as they are, and the title is drawn in the picture's letters by itself.
3. **Build, `make` and `look`** as in steps 3 to 5. Then compare your frames with the picture, one thing after the other: background, letters, sides, the shadows' direction and edges, the weight of the font. Correct the field and go round again until both could come from the same film. Two rounds are normal.
4. **Can you read everything at once?** If the small words are too thin for the background, write the same name into `"small_font"` as into `"font"`, that makes them fat. If a sung word hardly differs from a waiting one, the report says so: make one of the two colours darker or lighter, even if the picture has it otherwise.
5. **Tell the person** what you took from the picture and what the film doesn't have.

Neon, glass, wood and other textures, smoke or a photo behind the letters have no key. Build the nearest look with the field first, then change the words' nodes as "When you need to know more about the plugins" says. Leave the nodes that end in `_shadow` alone.

## Change it later

- **By words** ("make the gold line blue", "the camera should climb on 'sky'"): change the line in `song.json`, build, `make`. To show a change quickly, render only its line, from a few frames before its first word to the first word of the next line: `python <skill>/scripts/in_resolve.py render <the song's folder> "SONG NAME, blue fire" work/song.json 330 425`. Check the part with the same two frames: `python <skill>/scripts/check.py <the part> work/song.json <the song> work/check-part 330 425`. Render the whole film again when the person has no more changes or asks for it.
- **By hand:** all camera keyframes are on one node, `CAMERA`: `X`, `Y`, `Z` (the point it looks at), `Orbit`, `Tilt`, `Distance` and `Focus`. `HALL_LIGHTS` holds the hall's light (another look has it only with pillars). Every word is a node with its own name in capitals, with a number behind it if the name is taken. Changes made by hand are lost when the film is built again.
- **Another size:** `"size": [1080, 1920]` in the song file makes a vertical video, `[3840, 2160]` makes 4K. Build and `make` again. Every size gets a Resolve project of its own, because Resolve draws a Fusion clip in the project's size. 4K renders much slower: on a small Mac a frame took 7 seconds instead of one, a strong graphics card is faster. So do all the work in Full HD, change the size only for the last render, render one second of it first, and tell the person how long the whole film will take.
- **Letters:** `python <skill>/scripts/textizo3d_flight.py fonts` lists the fonts that work; `"font": "Inter Black"` is the default for the big words, `"small_font"` sets the small ones (left out: the thinner Medium of the same font if the list has one, otherwise the same font). `"grain": false` and `"hall": false` leave out the film grain and the pillars.

## When you need to know more about the plugins

For a lyric video like this one you don't: the tool already knows every setting it uses. But when the person or their picture wants something the song file has no field for, such as glass or neon letters, a texture, or another animation for the title, don't guess the names of controls. Look them up in Clipizo's own guides, one for each plugin, with every control, its default and ready looks:

- **Textizo3D** (all words in 3D): https://github.com/Clipizo/textizo3d_skill
- **TextizoFX** (the title): https://github.com/Clipizo/textizofx_skill

Each has one long guide (`Textizo3D AI Guide.md`, `TextizoFX AI Guide.md`). Search it for what you need instead of reading it all. Then change that word's node in `work/song.setting`, and its reflection, the node with the same name and `_mirror`. Run `make` again, but don't build again: a build writes the file anew and your change is gone. Look at a frame before you render.

## A whole song

Build it in parts of about 30 seconds: pasting takes much longer the bigger a composition gets. Keep the whole song in one `song.json`. For each part change only `start` and `end`, and build it into its own `.setting`; the frames stay the song's. End a part a few frames before the first word of the next line and at least 0.4 seconds after the last word. Only the first part has the title. Run `make` for each part, or put all Fusion clips after each other on one timeline first and the song under them in one piece at the end.

## When something is wrong

| What you see | Why |
|---|---|
| Words missing, or one node after the paste | Textizo3D isn't installed, or Resolve wasn't restarted after installing it. |
| Every word is late or early by the same amount | The song under the film doesn't start at `start`. `check.py` shows by how much. |
| Only some words are off | Their frames in `times.json`: zoom in on them and correct `song.json`. |
| The picture stays black | `MediaOut1` isn't connected to the last node. |
| A letter with an accent or another alphabet sits badly | The tool guesses the width of letters it hasn't measured. Look at those words closely. |

Made by Clipizo (youtube.com/@Clipizo).
