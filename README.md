# Tiki's Learning Island

Nursery and age-5 learning games, rhymes and slokas, as an installable phone app.

Live at https://sharanuvl1-png.github.io/mehitha-learning/ (open in Chrome on Android, then menu > Add to Home screen / Install app).

The whole app is `index.html`; `sw.js` keeps it working offline and `manifest.webmanifest` makes it installable with its own icon. It moved here from the hey-claude repo's `kids/` folder so it installs as a separate app from the swing board.

## Levels and progress

- Three age levels: Little Learner (4), Big Explorer (5), Super Star (6). Tiki suggests the next level once enough games have 2+ crowns.
- Every scored game earns 1 to 3 crowns from how many answers were right first time.
- Each game has its own Level 1 to 3. Two rounds at 85%+ move it up (more questions, bigger numbers, fewer hints); two rounds under 50% move it back down.
- Today's Adventure swaps in a game the child found hard or hasn't played for 5 days, so older skills are kept fresh.
- For grown-ups: streak, weekly activity, per-world scores, "needs practice" list, and a backup code to restore progress on a new phone.
