# Third-party notices

MapleStats MCP's module layout and hosting middleware were informed by the
projects below, both under the MIT License. Their notices are kept here.

## ReyemTech mcp-canada

https://github.com/ReyemTech/mcp-canada

```text
MIT License

Copyright (c) 2026 Reyem Tech

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## EcuDataMCP

https://github.com/DweskZ/EcuDataMCP

```text
MIT License

Copyright (c) 2026 Ecuador MCP Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Optional OCR components

Reading scanned PDF pages (`MAPLE_OCR=1`, the `ocr` extra and the Docker image)
uses the components below. They are installed separately from this package,
not copied into it, and each keeps its own licence; the full texts ship with
the packages (Debian's `/usr/share/doc/<package>/copyright`, and the
`licenses/` folder of the pypdfium2 wheel).

- **Tesseract OCR** (https://github.com/tesseract-ocr/tesseract), Apache
  License 2.0. Run as a separate program (`tesseract`), through a pipe, never
  linked.
- **tessdata** language data (`eng`, `fra`; https://github.com/tesseract-ocr/tessdata_fast),
  Apache License 2.0.
- **Leptonica** (http://www.leptonica.org), the image library Tesseract uses,
  a BSD-style licence.
- **pypdfium2** (https://github.com/pypdfium2-team/pypdfium2), BSD-3-Clause or
  Apache License 2.0, and **PDFium** (https://pdfium.googlesource.com/pdfium/)
  and the libraries bundled in its binary, BSD-3-Clause and Apache License 2.0
  (the notices are in the wheel's `licenses/` folder).

PyMuPDF and MuPDF (AGPL-3.0, or a commercial licence from Artifex), Ghostscript
(AGPL) and poppler (GPL) are deliberately not used: their licences do not fit
redistribution of this package under the MIT License. The other OCR engines
considered need a runtime weight download, or have no wheel for the Python the
Docker image runs.

## Website fonts

The website (`site/assets/fonts/`) serves three font families under the
SIL Open Font License 1.1. Each family's full licence text sits beside its
files and is published with the site:

- **Source Serif 4**, Copyright 2014 The Source Serif 4 Project Authors
  (https://github.com/adobe-fonts/source-serif):
  `site/assets/fonts/OFL-source-serif-4.txt`
- **Source Sans 3**, Copyright 2010-2020 Adobe, with Reserved Font Name
  'Source' (https://github.com/adobe-fonts/source-sans):
  `site/assets/fonts/OFL-source-sans-3.txt`
- **IBM Plex Mono**, Copyright 2017 IBM Corp., with Reserved Font Name
  "Plex" (https://github.com/IBM/plex):
  `site/assets/fonts/OFL-ibm-plex-mono.txt`

The files are the Latin subset that Google Fonts
serves, unmodified.

The chat demo (`chat/static/fonts/`) serves copies of the same files,
with the same licence texts beside them.

## Chat demo scripts

The chat demo serves two libraries from `chat/static/vendor/`, copied
unmodified from cdnjs. Each file keeps its licence header:

- **marked** 12.0.2, Copyright (c) 2011-2024 Christopher Jeffrey, MIT License
  (https://github.com/markedjs/marked): `chat/static/vendor/marked.min.js`
- **DOMPurify** 3.4.17, (c) Cure53 and other contributors, Apache License 2.0
  and Mozilla Public License 2.0 (https://github.com/cure53/DOMPurify):
  `chat/static/vendor/purify.min.js`
