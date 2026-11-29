# Final checklist (the entrant does these; hard close 8:00 PM IST, aim for 6:00 PM)

## Before uploading
- [ ] Registered on https://www.wemakedevs.org/hackathons/flagsmith as a solo team (Track 04).
- [ ] Create the public repo as **github.com/Faizaanp/flagsmith-config-change** (README links already point there).
- [ ] Check nothing secret is included: `demo/app/flagsmith.json` is git-ignored (it holds the sandbox's client-side key); there are no API keys anywhere.

## Upload (from your own machine and your own GitHub account)
- [ ] Create a new public repo, add the folder's contents, push. CI runs the tests and the spec validator; check the badge goes green.
- [ ] On a second machine or a fresh clone, follow "Try it yourself" in the README once (or at least `python3 -m unittest discover -s tests` and `sh demo/replay.sh 0`).

## Video
- [ ] The finished video is `submission/video/demo-final.mp4` (2:16, your voiceover, subtitles burned in). Upload that one. Subtitles are already in the picture, so don't add YouTube captions (`subtitles.srt` is there only if you want searchable captions).
- [ ] Record from `submission/video-script.md` + `submission/demo-runbook.md`, before 6 PM (the rules say don't record in the final hour).
- [ ] Upload to YouTube as Unlisted; open the link in a private window to check it plays logged out.
- [ ] Put the link in `README.md` (top) and `submission/form.md`.

## Submit
- [ ] Fill the form with `submission/form.md`, and tick **both Track 04 and Track 03**.
- [ ] Screenshot the confirmation.
- [ ] Read `submission/explain-it.md` once more: you must be able to explain every file.
