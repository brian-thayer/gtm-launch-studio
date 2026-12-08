# Fonts used to measure text (S40b)

These two files let the PowerPoint renderer measure how much room text takes, so a slide's text shrinks or
continues before it overflows. They are never embedded in a generated file. `office.font_files` in
`../visual.yaml` names them. Both licences allow redistribution with the licence text kept alongside.

| File | Family in `office.fonts` | Copyright notice (from the font's own name table) | Licence | Text |
|---|---|---|---|---|
| `Montserrat-Medium.ttf` | Montserrat Medium | Copyright 2011 The Montserrat Project Authors (https://github.com/JulietaUla/Montserrat) | SIL Open Font License 1.1 | `OFL-Montserrat.txt` |
| `Roboto-Light.ttf` | Roboto Light | Copyright 2011 Google Inc. All Rights Reserved. | Apache License 2.0 | `Apache-2.0.txt` |

Roboto Mono (`office.fonts.mono`) has no file here: code spans are measured in the body face, which is
narrower than the mono face by roughly a fifth, more than the renderer's 5% width margin covers. Add
`RobotoMono-Regular.ttf` (Apache 2.0) and an `office.font_files` entry if drafts use many code spans.

The brand typeface, Spezia, is not copied: it is a licensed font, not an open one. Without a file for a
family the renderer estimates from character counts, as it did before S40b.
