# Contributing

Thanks for helping. This is a private, non-commercial fan project. It is
source only: the repository holds no game data, and it has to stay that way.

## The one hard rule

Never upload anything that came from the retail game, here or anywhere on
GitHub (issues, PR comments and attachments count too):

- ROMs, disc images, `.map` files or other game files;
- data extracted or converted from them: geometry, collision, textures,
  sprites, palettes, audio, text, weapon tables;
- build outputs that embed that data (`.sfc`, `.nes`, `build/`);
- screenshots, captures or video of game content;
- tool binaries.

Everything you extract lives in the ignored folders (`private/`, `build/`,
`src/gen/`, ...) on your own machine. See `BUILDING.md` for how to produce it
from your own copy of the game.

## Setup

1. Accept the invitation, then clone the repo.
2. Install the push guard as your pre-push hook. It refuses pushes that
   contain local-only paths, game file types, binary content, generated files
   or large files:

   ```sh
   cp tools/halo-push-guard.sh .git/hooks/pre-push
   git config remote.origin.haloMode collab
   ```

   Never push with `--no-verify`.
3. Build following `BUILDING.md`.

## Workflow

- Branch from `main`, open a pull request into `main`. Direct pushes to
  `main` are blocked; the maintainer (@kaboggs) reviews and merges.
- The `push-guard` check must pass. It runs the same checker on GitHub, but it
  can only report a bad file after the upload, which is why the local hook
  matters.
- If you change a generator, commit the generator, not its output.
- Credit any outside code in `NOTICES.md` with its licence. Code under
  licences that conflict with the project's licence can't be merged.
- If something retail-derived does get pushed, tell the maintainer (@kaboggs) right away and don't
  push on top of it. Removing it needs a history rewrite.

## Licence of contributions

The repository licence is still to be decided (`LICENSE` will appear before
any public release). By opening a pull request you agree that your
contribution may be published under the licence the maintainer chooses for the
project's original code.
