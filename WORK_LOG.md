# DUBLBond work log

## 2026-12-10 (America/Chicago)

- 22:35 CST. Started M0 by reading the three project documents and checking Git, the local toolchain, and the repository contents. The folder contains the three supplied Markdown files and has no Git metadata.
- 22:38–22:44 CST. Registry DNS and the default uv cache were restricted in the sandbox. Scoped approval gave registry access, and a repository-local cache avoided the default cache permission errors. Initialized Git on `main`. Built the Python and frontend environments and generated both lockfiles. Node was already installed, so I checked the published checksum and unpacked npm 11.17.0 under `.tooling/`.
- 22:44–22:48 CST. The chemistry probe caught a stereo flip caused by artistic MOL coordinates. It verified the identity after reading each export, withheld the failing MOL files, and produced safe conventional MOL and artistic CXSMILES variants. The SVG probe matched a transformed arc and a clipped dashed path against expected raster pixels. Text needed an explicitly configured local font.
- 22:48–22:54 CST. The React 19 install raised Ketcher transitive peer warnings. React 18.3.1 resolved that conflict. Vite had externalized the Node `events` API, so I resolved its browser implementation in the build. The first automated canvas test timed out on a guessed test ID. Switching to the toolbar's accessible name passed. The other browser test verified the same oxygen attachment after RDKit atom reordering and Ketcher reimport. Two Windows pytest runs passed 15 tests each.
- 22:55 CST. Checked wheel resolution with the frozen dependencies for all six supported OS and Python combinations. The existing WSL installation contains only Docker Desktop's distribution, and the Docker Linux engine pipe is unavailable. A real Linux or Apple Silicon run remains pending.
- 22:56 CST. Finished M0 verification. Four fresh Windows pip installs passed. Recorded the output paths and decisions, then prepared the local M0 commit.
- 22:57 CST. The staged whitespace check flagged Markdown hard breaks in the tracker. Replaced them with blank lines and standardized LF for tracked text before committing.
