# Speak from Shortcuts

The Shortcuts app runs the `cns` command with its "Run Shell Script" action.

## Once

1. In Clone'n'Speak open **API & Bridge**, switch on **Enable local API** and press **Install the cns command**.
2. Under **API key** press **Copy**, then in Terminal save the key to a file only you can read. The key goes from the
   clipboard to the file, so it does not get into the shell history:

   ```sh
   (umask 077; mkdir -p ~/.config && pbpaste > ~/.config/cns-key)
   ```

   After **Rotate** repeat this step.

## The shortcut

1. New shortcut, add **Run Shell Script**.
2. Shell: `zsh`. Input: the text (for example **Ask for Input** or **Get Clipboard** before it).
   Pass Input: **to stdin**.
3. Script (put the name of your voice):

   ```sh
   export CNS_KEY="$(cat ~/.config/cns-key)"
   ~/.local/bin/cns say --voice "Anna"
   ```

The text is spoken aloud. To get a file instead, add `-o ~/Desktop/speech.m4a` (`.wav`, `.flac` or `.m4a`).

Clone'n'Speak must be running. If it is closed or the API is off, `cns` says so and ends with code 2.

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | the app answered with an error (its text is printed) |
| 2 | the app is not running, or its API is off |
| 3 | no key, or a wrong one |
| 64 | wrong arguments |

Other commands: `cns voices`, `cns status`, `cns version`.
