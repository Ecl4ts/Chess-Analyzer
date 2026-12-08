# Changelog

Chess Helper shows this file's newest section the first time a new version is opened, and uses it to describe updates. Keep each version under a `## <version>` heading, newest first.

## 26.2.0 — 2026-12-08

### Faster answers
- **Thinks on the opponent's turn.** While they think, Stockfish prepares answers to their three most likely replies. If they play one of them, the best move appears almost instantly. Turn it off under Settings → Engine → *Think ahead on the opponent's turn*.
- **No extra scan delay.** The optional 0.4 s wait after the board stops moving is removed once. Motion detection already waits for pieces to settle. You can still set a delay again in Settings.
- **One line when only one arrow is drawn.** If the overlay shows *Best move only* and candidate moves are off, Stockfish searches a single line. It reaches the same depth about 40% faster.

### New
- **Automatic updates.** Chess Helper checks GitHub for a new version on startup and can download and install it for you (Windows). On macOS and Linux it opens the download page.
- **What's new pop-up.** It shows this changelog once after each update.
- **License.** Chess Helper is now under the MIT License with a non-commercial condition (see `LICENSE`).

## 26.1.0 — 2026-12-07

- Versions now follow the *year.feature.fix* scheme.
- New overlay buttons: **auto-detect board**, **swap side** and **keybinds**.
- The keybinds panel lists every hotkey and has a close button.
- Added a swap-side hotkey and button to the main window.
- The board outline now glows.
- Added a **Download Stockfish** button to the engine settings.

## Earlier versions

- The first releases (1.x, before the version scheme changed). Chess Helper reads the board from the screen, tracks the game and draws Stockfish's best move on an overlay.
- Builds for Windows, macOS and Linux.
