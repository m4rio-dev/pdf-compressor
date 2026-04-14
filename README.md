# PDF Compressor

Batch PDF optimizer with intelligent image recompression and dark GUI.

## Features

- **Image recompression** — re-encodes embedded images as progressive JPEG with configurable quality (30–95)
- **DPI downscaling** — limits image resolution to target DPI (120–400)
- **Metadata stripping** — removes PDF metadata for smaller files
- **Fast mode** — structure-only optimization (garbage collection + deflate), skips image processing
- **Batch processing** — compress multiple PDFs at once
- **Drag & drop** — drop files directly onto the window (requires `tkinterdnd2`)
- **DPI-aware UI** — scales correctly on high-DPI displays
- **Dark theme** — easy on the eyes

## Usage

```
python compress.py
```

Or double-click `START.bat` on Windows.

## Requirements

```
pip install -r requirements.txt
```

- Python 3.10+
- PyMuPDF (fitz)
- Pillow
- tkinterdnd2 (optional, enables drag & drop)

## How it works

1. Opens each PDF with PyMuPDF
2. Extracts embedded images (skips images < 5 KB)
3. Re-encodes as optimized progressive JPEG at target quality
4. Downscales images exceeding the max DPI setting
5. Saves with garbage collection (`garbage=4`), deflate compression, and structure cleanup
6. Outputs to a `compressed/` subfolder next to the original

## Output

Compressed files are saved as `<filename>-compressed.pdf` in a `compressed/` folder next to the source files.

## License

MIT
