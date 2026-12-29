# 3D lyric video

A skill for Claude Code and other AI agents. Give it a song, and it builds a lyric video in DaVinci Resolve: metal words in a dark hall, one camera that flies through the letters, every word lit on the moment it is sung, and a push on every kick.

![Nine frames of a film an AI agent made with this skill](reference/look.jpg)

## What you need

- **DaVinci Resolve**, best the newest version (tested with 21.2). With Resolve Studio the agent does everything. With the free version it prepares everything and you paste it in by hand.
- **Textizo3D**, a free plugin, version 1.5.4 or newer: [clipizo.com/textizo3d](https://clipizo.com/textizo3d). If yours is older, install the new one over it. Restart Resolve afterwards.
- **TextizoFX** for a nicer title, also free, if you like (version 1.5.8 or newer): [clipizo.com/textizofx](https://clipizo.com/textizofx)
- **Python 3** and **ffmpeg**. If you don't have them, ask your agent to install them.
- **An AI agent that can run programs on your computer**, for example Claude Code.

## Your song

Make a folder and put four files in it:

| File | What |
|---|---|
| `Song.wav` | The song |
| `Drums.wav` | Only the drums |
| `Vocals.wav` | Only the voice |
| `lyrics.txt` | The lyrics, one line per sung line, with every repeat written out |

The drums and the voice come from a stem splitter, also called a vocal remover. MP3 files work too.

## Install

Copy the folder `3d-lyric-video` into `.claude/skills/` inside your song's folder. To have it in every project, copy it into `.claude/skills/` in your user folder instead.

With another agent, put the folder next to your song and tell the agent to read `3d-lyric-video/SKILL.md` first.

## In Resolve Studio, once

Open Preferences > System > General, set "External scripting using" to **Local**, save, and restart Resolve.

## Then say

> Make a 3D lyric video of the first verse and chorus of the song in this folder. It's called "YOUR SONG". Resolve is open.

A film of 30 seconds takes 30 to 45 minutes. Half of that is Resolve rendering the motion blur.

For something bigger, like glass or neon letters, your agent can look things up in the plugins' own guides: [Textizo3D](https://github.com/Clipizo/textizo3d_skill) and [TextizoFX](https://github.com/Clipizo/textizofx_skill). The skill tells it where they are.

To change something small, just say it: "make the word fire bigger", "the camera should climb on 'higher'", "the second line in blue". You can also change it yourself in Fusion: all the camera's keyframes are on the node called `CAMERA`.

## Another look

The look comes from the picture `reference/look.jpg` in the skill's folder. Put your own picture there in its place, or a `look.jpg` or `look.png` next to your song, and say:

> Make it in the look of the picture.

The agent takes the colours, the material, the light, the shadows and the background from it. The camera's flight stays the same. Pictures of 3D letters on a plain background work best: plaster, paper, plastic, gold. If your picture has neon, glass, wood or a photo behind the letters, you get the nearest thing first.

## Good to know

- The first run downloads a small speech model (95 MB). It finds the words in the voice on your own computer. Your song isn't uploaded anywhere by these scripts.
- Songs with a clear beat and clear singing work best. It's tested with English and German songs. For another language, tell the agent which one it is: it writes down how the lines sound first.
- The film is Full HD. Ask for a vertical video or for 4K if you want one. 4K renders much slower, on a small computer about two hours for 30 seconds.
- You need the rights to the song if you publish the video.

Made by [Clipizo](https://youtube.com/@Clipizo).
