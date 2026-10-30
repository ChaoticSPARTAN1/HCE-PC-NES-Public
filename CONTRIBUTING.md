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

- Branch from `main`, open a pull request into `main`. Don't push to `main`
  directly. The maintainer (@ChaoticSPARTAN1) is asked for review
  automatically (`.github/CODEOWNERS`), reviews, and merges. The repository is
  private on a free plan, so GitHub can't technically block a direct push;
  the rule holds by agreement.
- The `push-guard` check must pass. It runs the same checker on GitHub, but it
  can only report a bad file after the upload, which is why the local hook
  matters.
- If you change a generator, commit the generator, not its output.
- Credit any outside code in `NOTICES.md` with its licence. Code under
  licences that conflict with the project's licence can't be merged.
- If something retail-derived does get pushed, tell the maintainer
  (@ChaoticSPARTAN1) right away and don't push on top of it. Removing it needs
  a history rewrite.

## Step by step

1. Accept the invitation: open the e-mail or
   `https://github.com/ChaoticSPARTAN1/HCE-PC-NES-Public/invitations`.
2. Clone the repository and install the push guard (see Setup):

   ```sh
   git clone https://github.com/ChaoticSPARTAN1/HCE-PC-NES-Public.git
   cd HCE-PC-NES-Public
   cp tools/halo-push-guard.sh .git/hooks/pre-push
   git config remote.origin.haloMode collab
   ```

3. Start a branch for each change, named after you and the topic:

   ```sh
   git switch main && git pull
   git switch -c yourname/short-topic
   ```

4. Make small, focused commits, then push the branch:

   ```sh
   git push -u origin yourname/short-topic
   ```

5. Open a pull request into `main`, either with GitHub's "Compare & pull
   request" button or with `gh pr create --base main`. Fill in the template:
   what changed, and how you tested it.
6. The `push-guard` check runs on the pull request. If it fails, fix the cause
   and push more commits to the same branch; the pull request updates itself.
7. The maintainer reviews. Answer comments and push fixes to the same branch.
   When it's approved, the maintainer merges it.
8. Afterwards, update your copy and delete the branch:

   ```sh
   git switch main && git pull
   git branch -d yourname/short-topic
   ```

To bring a long-running branch up to date: `git fetch origin` then
`git rebase origin/main`, or `git merge origin/main`.

## Licence of contributions

The repository licence is still to be decided (`LICENSE` will appear before
any public release). By opening a pull request you agree that your
contribution may be published under the licence the maintainer chooses for the
project's original code.
