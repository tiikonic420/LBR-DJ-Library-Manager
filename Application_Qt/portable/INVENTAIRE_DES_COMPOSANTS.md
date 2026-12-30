# Inventaire des composants — PERFORMANCE 3.1.0 RC1

Portable Windows x64. Les textes de licence sont dans le dossier `Licences` du portable ; les emplacements des binaires partent de `_internal/python`.
Aucun composant tiers n'est modifié. `VERSIONS.json` nomme les trois fichiers de Pillow qui ne sont pas livrés, à cause d'une faille publiée.

## Logiciel LBR

| Composant | Version | Licence | Sources | Texte |
| --- | --- | --- | --- | --- |
| LBR DJ Library Manager, interface et service 3.1 | 3.1.0 RC1 | GPL-3.0-or-later | `_internal/app/Application_Qt` | `LICENSE.txt` |
| Moteurs LBR, dont RekordSync 6.0 | 3.0.1, inchangés | GPL-3.0-or-later | `_internal/app/Sources_application` | `LICENSE.txt` |

## Qt

| Composant | Version | Licence | Sources | Emplacement | Texte |
| --- | --- | --- | --- | --- | --- |
| Qt (Core, Gui, Widgets, quatre greffons, traduction française) | 6.12.1 | LGPL-3.0-only | https://download.qt.io/official_releases/qt/6.12/6.12.1/ | `Lib/site-packages/PySide6` | `Qt/LGPL-3.0.txt`, `Qt/LISEZ-MOI-QT.txt` |
| PySide6-Essentials | 6.12.1 | LGPL-3.0-only | https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/ | `Lib/site-packages/PySide6` | idem |
| shiboken6 | 6.12.1 | LGPL-3.0-only | même archive que PySide6 | `Lib/site-packages/shiboken6` | idem |

### Composants tiers intégrés aux fichiers Qt livrés

Relevé dans les fichiers d'attribution des sources officielles 6.12.1, limité à Windows x64 et aux modules livrés. Textes : `Qt/composants`.

| Composant | Version | Licence | Origine | Texte |
| --- | --- | --- | --- | --- |
| Adobe Glyph List For New Fonts | 1.7 | BSD-3-Clause | https://github.com/adobe-type-tools/agl-aglfn | `Adobe-Glyph-List.txt` |
| Apache Tika MimeType Definitions | c29724782854 | Apache-2.0 | https://github.com/apache/tika/tree/main/tika-core/src/main/resources/org/apache/tika/mime | `Apache-Tika-MimeTypes.txt` |
| BLAKE2 (reference implementation) | ed1974ea8343 | CC0-1.0 OR Apache-2.0 | https://blake2.net/ | `BLAKE2.txt` |
| D3D12 Memory Allocator | v3.1.0 | MIT | https://github.com/GPUOpen-LibrariesAndSDKs/D3D12MemoryAllocator | `D3D12-Memory-Allocator.txt` |
| Mipmap generator for D3D12 | 0aa79bad7899 | MIT | https://github.com/microsoft/DirectX-Graphics-Samples | `D3D12-Mipmap-Generator.txt` |
| Efficient Binary-Decimal and Decimal-Binary Conversion Routines for IEEE Doubles | 3.4.0 | BSD-3-Clause | https://github.com/google/double-conversion | `double-conversion.txt` |
| Easing Equations by Robert Penner | sans numéro | BSD-3-Clause | http://robertpenner.com/easing/ | `Easing-Equations.txt` |
| Emoji Segmenter | 0.4.0 | Apache-2.0 | https://github.com/google/emoji-segmenter | `Emoji-Segmenter.txt` |
| Freetype 2 - Bitmap Distribution Format (BDF) support | sans numéro | MIT | http://www.freetype.org | `FreeType-BDF.txt` |
| Freetype 2 - Portable Compiled Format (PCF) support | sans numéro | MIT AND MIT-open-group | http://www.freetype.org | `FreeType-PCF.txt` |
| Anti-aliasing rasterizer from FreeType 2 | sans numéro | FTL OR GPL-2.0-only | http://www.freetype.org | `FreeType-Rasterizer.txt` |
| Freetype 2 - zlib | sans numéro | Zlib | http://www.freetype.org | `FreeType-zlib.txt` |
| Freetype 2 | 2.15.0 | FTL OR GPL-2.0-only | http://www.freetype.org | `FreeType.txt` |
| HarfBuzz-NG | 15.1.0 | MIT | http://harfbuzz.org | `HarfBuzz.txt` |
| ICU, données `icudtl.dat` | 74 | Unicode-3.0 | https://github.com/unicode-org/icu | `ICU-74.txt` |
| LibJPEG-turbo | 3.2.1 | IJG AND BSD-3-Clause | http://libjpeg-turbo.virtualgl.org/ | `libjpeg-turbo.txt` |
| LibPNG | 1.6.59 | Libpng AND libpng-2.0 | http://www.libpng.org/pub/png/libpng.html | `libpng.txt` |
| MD4 | sans numéro | CC0-1.0 | sources de Qt 6.12.1 | `MD4.txt` |
| MD4C | 0.6.0 | MIT | https://github.com/mity/md4c | `MD4C.txt` |
| MD5 | sans numéro | CC0-1.0 | sources de Qt 6.12.1 | `MD5.txt` |
| OpenGL ES 2 Headers | Revision 27673 | MIT | https://www.khronos.org/ | `OpenGL-ES2-Headers.txt` |
| OpenGL Headers | Revision 27684 | MIT | https://www.khronos.org/ | `OpenGL-Headers.txt` |
| PCRE2 - Stack-less Just-In-Time Compiler | 10.49 | BSD-2-Clause | http://www.pcre.org/ | `PCRE2-SLJIT.txt` |
| PCRE2 | 10.49 | LicenseRef-BSD-3-Clause-with-PCRE2-Binary-Like-Packages-Exception | http://www.pcre.org/ | `PCRE2.txt` |
| sRGB color profile icc file | sans numéro | LicenseRef-ICC-License | http://www.color.org/ | `Profil-sRGB-ICC.txt` |
| Python | 3.7.0 | Python-2.0 | https://www.python.org/ | `Python-3.7-signature.txt` |
| Secure Hash Algorithm SHA-1 | sans numéro | LicenseRef-SHA1-Public-Domain | http://www.dominik-reichl.de/projects/csha1/ | `SHA-1.txt` |
| Secure Hash Algorithm SHA-3 - brg_endian | 1.0.0 | BSD-2-Clause | sources de Qt 6.12.1 | `SHA-3-brg_endian.txt` |
| Secure Hash Algorithm SHA-3 - Keccak | 3.2 | CC0-1.0 | sources de Qt 6.12.1 | `SHA-3-Keccak.txt` |
| Secure Hash Algorithms SHA-384 and SHA-512 | sans numéro | BSD-3-Clause | sources de Qt 6.12.1 | `SHA-384-SHA-512.txt` |
| SipHash Algorithm | sans numéro | CC0-1.0 | https://131002.net/siphash/ | `SipHash.txt` |
| Smooth Scaling Algorithm | sans numéro | BSD-2-Clause AND Imlib2 | sources de Qt 6.12.1 | `Smooth-Scaling.txt` |
| TinyCBOR | 7.1 | MIT | https://github.com/intel/tinycbor | `TinyCBOR.txt` |
| tl::expected | 41d3e1f48d68 | CC0-1.0 | https://github.com/TartanLlama/expected/ | `tl-expected.txt` |
| Unicode Common Locale Data Repository (CLDR) | v48.2 | Unicode-3.0 | https://cldr.unicode.org/ | `Unicode-CLDR.txt` |
| Unicode Character Database (UCD) | révision 36 | Unicode-3.0 | https://www.unicode.org/ucd/ | `Unicode-UCD.txt` |
| Vulkan Memory Allocator | 3.3.0 | MIT | https://github.com/GPUOpen-LibrariesAndSDKs/VulkanMemoryAllocator | `Vulkan-Memory-Allocator.txt` |
| Vulkan API Registry | 1.4.308 | Apache-2.0 OR MIT | https://www.khronos.org/ | `Vulkan-Registry.txt` |
| WebGradients | sans numéro | MIT | https://webgradients.com/ | `WebGradients.txt` |
| Wintab API | sans numéro | LicenseRef-Lcs-Telegraphics | sources de Qt 6.12.1 | `Wintab.txt` |
| X Server helper | sans numéro | X11 AND HPND | https://www.x.org/ | `X-Server-Helper.txt` |
| XSVG | 0.2.1 | HPND-sell-variant | https://cairographics.org/snapshots/ | `XSVG.txt` |
| Data Compression Library (zlib) | 1.4 | Zlib | https://zlib.net/ | `zlib.txt` |

## Python et ses bibliothèques

| Composant | Version | Licence | Sources | Emplacement | Texte |
| --- | --- | --- | --- | --- | --- |
| Python (CPython) | 3.13.16 | PSF-2.0 | https://www.python.org/ftp/python/3.13.16/ | `python.exe`, `python313.dll`, `DLLs`, `Lib` | `Python.txt`, `Complements/Python-3.13.16-composants-incorpores.txt` |
| OpenSSL (Python) | 3.5.9 | Apache-2.0 | https://github.com/openssl/openssl/tree/openssl-3.5.9 | `DLLs/libcrypto-3.dll`, `DLLs/libssl-3.dll` | `Native/OpenSSL-3.5.9-Apache-2.0.txt` |
| SQLite | 3.50.4 | Domaine public | https://www.sqlite.org/src | `DLLs/sqlite3.dll` | sans objet : domaine public |
| Tcl/Tk | 8.6 | TCL | https://www.tcl-lang.org/software/tcltk/ | `DLLs/tcl86t.dll`, `DLLs/tk86t.dll`, `tcl` | `Python.txt`, `_internal/python/tcl/tk8.6/license.terms` |
| zlib | 1.3.1 | Zlib | https://zlib.net | `DLLs/zlib1.dll` | `Native/zlib-1.3.1.txt` |
| Expat | 2.8.5 | MIT | https://github.com/libexpat/libexpat | `DLLs/pyexpat.pyd` | `Native/Expat-2.8.5-MIT.txt` |
| XZ Utils (liblzma) | 5.2.5 | Domaine public | https://tukaani.org/xz/ | `DLLs/_lzma.pyd` | `Native/xz-5.2.5-COPYING.txt` |
| bzip2 | 1.0.8 | bzip2-1.0.6 | https://sourceware.org/bzip2/ | `DLLs/_bz2.pyd` | `Python.txt` |
| libffi | 3.4.4 | MIT | https://github.com/libffi/libffi | `DLLs/libffi-8.dll` | `Python.txt` |
| libmpdec, mimalloc et autres codes incorporés à Python | voir le texte | BSD-2-Clause, MIT et autres | https://docs.python.org/3.13/license.html | `python313.dll`, `DLLs` | `Complements/Python-3.13.16-composants-incorpores.txt` |

## Paquets Python

| Composant | Version | Licence | Sources | Emplacement | Texte |
| --- | --- | --- | --- | --- | --- |
| bidict | 0.24.1 | MPL-2.0 | https://github.com/jab/bidict | `Lib/site-packages/bidict` | `bidict-0.24.1.dist-info` |
| construct | 2.10.70 | MIT | https://github.com/construct/construct | `Lib/site-packages/construct` | `construct-2.10.70.dist-info` |
| greenlet | 3.2.4 | MIT AND PSF-2.0 | https://github.com/python-greenlet/greenlet | `Lib/site-packages/greenlet` | `greenlet-3.2.4.dist-info` |
| mutagen | 1.48.1 | GPL-2.0-or-later | `Licences/mutagen-1.48.1-source.tar.gz`, joint ; https://github.com/quodlibet/mutagen | `Lib/site-packages/mutagen` | `mutagen-1.48.1.dist-info` |
| NumPy | 2.2.6 | BSD-3-Clause | https://github.com/numpy/numpy | `Lib/site-packages/numpy` | `numpy-2.2.6.dist-info` |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging | `Lib/site-packages/packaging` | `packaging-26.3.dist-info` |
| Pillow | 13.0.0 | MIT-CMU | https://github.com/python-pillow/Pillow | `Lib/site-packages/PIL` | `pillow-13.0.0.dist-info` |
| psutil | 7.0.0 | BSD-3-Clause | https://github.com/giampaolo/psutil | `Lib/site-packages/psutil` | `psutil-7.0.0.dist-info` |
| pyrekordbox | 0.4.4 | MIT | https://github.com/dylanljones/pyrekordbox | `Lib/site-packages/pyrekordbox` | `pyrekordbox-0.4.4.dist-info` |
| python-dateutil | 2.9.0.post0 | Apache-2.0 OR BSD-3-Clause | https://github.com/dateutil/dateutil | `Lib/site-packages/dateutil` | `python_dateutil-2.9.0.post0.dist-info` |
| rekordbox-playlist-sync (rbsync) | 0.2.0 | MIT | `Licences/rbsync-source.zip`, joint | `Lib/site-packages/rbsync` | `rbsync-MIT.txt` |
| six | 1.17.0 | MIT | https://github.com/benjaminp/six | `Lib/site-packages/six.py` | `six-1.17.0.dist-info` |
| SQLAlchemy | 2.0.44 | MIT | https://github.com/sqlalchemy/sqlalchemy | `Lib/site-packages/sqlalchemy` | `sqlalchemy-2.0.44.dist-info` |
| sqlcipher3-wheels | 0.5.7 | Zlib | https://pypi.org/project/sqlcipher3-wheels/ | `Lib/site-packages/sqlcipher3` | `sqlcipher3_wheels-0.5.7.dist-info` |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions | `Lib/site-packages/typing_extensions.py` | `typing_extensions-4.16.0.dist-info` |

### Codes tiers incorporés à ces paquets

| Composant | Version | Licence | Incorporé à | Texte |
| --- | --- | --- | --- | --- |
| OpenBLAS, LAPACK et bibliothèque d'exécution GCC | voir le texte | BSD-3-Clause, GPL-3.0 avec exception GCC | NumPy | `numpy-2.2.6.dist-info/LICENSE.txt` |
| SQLCipher | 4.12.0 | BSD-3-Clause | sqlcipher3-wheels | `Native/SQLCipher-4.12.0-BSD.txt` |
| OpenSSL | 3.6.0 | Apache-2.0 | sqlcipher3-wheels | `Native/OpenSSL-3.6.0-Apache-2.0.txt` |
| SQLite | 3.51.1 | Domaine public | sqlcipher3-wheels | sans objet : domaine public |
| Brotli | 1.2.0 | MIT | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| FreeType | 2.14.3 | FTL | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| HarfBuzz | 14.5.0 | MIT | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| Little CMS | 2.19.1 | MIT | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| libavif et libyuv | 1.4.2 | BSD-2-Clause, BSD-3-Clause | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| libjpeg-turbo | 3.2.0 | IJG et BSD-3-Clause | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| libpng | 1.6.58 | libpng-2.0 | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| libwebp | 1.6.0 | BSD-3-Clause | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| OpenJPEG | 2.5.4 | BSD-2-Clause | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| LibTIFF | 4.7.2 | libtiff | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| XZ Utils | 5.8.4 | Domaine public (0BSD) | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| zlib-ng | 2.3.3 | Zlib | Pillow | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| libaom | 3.14.1 | BSD-2-Clause et licence de brevets AOM 1.0 | Pillow | `Complements/Pillow-libaom-3.14.1.txt` |
| dav1d | 1.5.3 | BSD-2-Clause | Pillow | `Complements/Pillow-dav1d-1.5.3.txt` |
| Raqm | 0.11.0 | MIT | Pillow | `Complements/Pillow-raqm-0.11.0.txt` |

## Microsoft

| Composant | Emplacement | Conditions |
| --- | --- | --- |
| Bibliothèques d'exécution Visual C++ (`vcruntime140*`, `msvcp140*`, `concrt140`, `vcamp140`, `vccorlib140`, `vcomp140`) | `python.exe`, `PySide6`, `shiboken6`, `numpy.libs` | Livrées telles que les fournissent Python, Qt et NumPy, sans modification. Conditions de Microsoft, rappelées à la fin de `Python.txt` ; elles ne restreignent pas les droits GPL sur le code LBR. |

## Non livrés

FFmpeg, utilisé par les tests seulement. `pip`, utilisé à la construction de la 3.0.1 seulement.
