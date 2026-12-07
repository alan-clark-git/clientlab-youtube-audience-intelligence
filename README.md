# ClientLab YouTube Audience Intelligence

A free research skill by Alan Clark, founder of [ClientLab](https://www.clientlab.io). Give it a YouTube channel and a video count. It collects retrievable comments and replies and writes an Audience Psychology Brief about what your audience tries, wants, struggles with and distrusts. You get a Markdown brief in your working folder and the same brief in the conversation.

## Install

Paste this into a local Codex or Claude Code chat.

> Install ClientLab YouTube Audience Intelligence from https://github.com/alan-clark-git/clientlab-youtube-audience-intelligence. Read the README and carry out the full personalised installation for this agent. Ask me about my target audience before creating or registering the skill, then install and verify it.

You describe your audience once. Your agent turns your answer into research criteria and installs one skill, `youtube-audience-intelligence`, with its own Python environment. Allow downloads and access to your personal skills folder if your agent asks.

## Run

> Run YouTube Audience Intelligence on @ExampleChannel's latest 30 videos.

You can also give the agent a channel name or link. It will ask which channel you mean if the name is ambiguous. Start a fresh chat if the skill has just been installed and does not appear yet. You can also invoke it as `$youtube-audience-intelligence` in Codex or `/youtube-audience-intelligence` in Claude Code.

## Change, update or uninstall

- **Change the audience.** Ask your agent to reconfigure this skill with a new audience. It repeats the one-time audience interview and installs the new profile.
- **Update.** Ask your agent to update from this repository and keep your audience. It runs the installer with your saved profile.
- **Uninstall.** Ask your agent to uninstall this skill from the agent you use. Research runs stay in the working folders where you created them.

## Requirements and limits

- Use local Codex or Claude Code with shell access, Python 3.11 or newer, `venv` and `pip`. Installation needs access to GitHub and PyPI. Research needs access to YouTube.
- The collector takes the first distinct video entries in the order YouTube returns for the channel's Videos tab. It uses that order as “latest” and does not fetch the separate Shorts or Live tabs.
- Deleted, hidden, disabled or inaccessible comments may be unavailable. A failed video, short listing or interrupted pagination is reported in the run manifest and, where applicable, the brief. The dataset contains the rows the downloader retrieved, with optional metadata only where available. Parsed publication timestamps are estimates.
- Research files and the saved audience profile live on your machine. The agent you already use reads the research to write the brief under that agent's data settings. The skill needs no separate AI service or API key. Keep research files and profiles out of version control.
- Clean installs into both skill directory layouts and discovery in the Codex client were checked on macOS with Python 3.13. Windows, Linux and the Claude Code client were not exercised.

## Installation instructions for Codex and Claude Code

1. Fetch this repository into a temporary local working area. A Git checkout or GitHub source archive works. Use the host running the user's local agent. Select `--agent codex` for Codex or `--agent claude-code` for Claude Code. Verify a Python 3.11+ interpreter that supports `venv` and `ensurepip`. On macOS use `python3` from [Python.org](https://www.python.org/downloads/macos/) or Homebrew. On Windows try `py -3` or `python` from [Python.org](https://www.python.org/downloads/windows/) or the user's package manager. On Linux use the distribution's Python and venv support, such as `python3` and `python3-venv` on Debian or Ubuntu. Guide the user if a prerequisite is missing. Use standard user-level installation where available and request permissions only for the blocked operation.
2. Run `python3 install.py status --agent codex`, substituting the interpreter and agent as needed. [Codex user skills](https://developers.openai.com/api/reference/cli) go in `~/.agents/skills/` and [Claude Code personal skills](https://code.claude.com/docs/en/skills) go in `~/.claude/skills/`.
3. If this is a fresh installation or the user explicitly requested a different audience, ask this question before writing the skill.

   > Who is your target audience? Please describe the people you want to understand, including any relevant characteristics, experience levels, circumstances or qualification criteria.

   Ask one focused follow-up if the answer does not distinguish an eligible commenter from an obvious mismatch. Use the answer to write a private JSON file called `audience-profile.json` outside the checkout and any shared or version-controlled folder. Provide the nine keys below with nonempty string values.

   | Key | What to write |
   | --- | --- |
   | `DESCRIPTION` | One line for skill discovery. Name the task, audience, result and when to invoke it. |
   | `OBJECTIVE` | What the research should explain about this audience. |
   | `AUDIENCE` | The audience definition, context and relevant experience. |
   | `INCLUSION` | Concrete indicators and eligibility rules for this audience. |
   | `EXCLUSION` | Observable signs of clear mismatch. Exclude beginners only when the target excludes them. |
   | `THEMES` | Questions about this audience's habits, barriers, motives and skepticism. |
   | `EXAMPLES` | Short hypothetical examples of what to retain, set aside or connect. |
   | `SIGNAL_LABEL` | One line naming the signal as it should appear in the Filter Check. |
   | `EXCLUSION_LABEL` | One line naming creator, noise and the relevant audience mismatches. |

   Read [the template](templates/SKILL.template.md) before writing the fields. Adapt all nine fields together so the description, rules, examples and Filter Check agree. For beginners learning photography, retain first-camera decisions and exposure confusion, and set aside commercial studio questions when they plainly come from a different audience. Tailor the language to the requested group. Keep the filtering, batch processing, synthesis and output rules in the template. The installer renders the fields into one `SKILL.md` and checks for unresolved placeholders.
4. For a fresh install, run `python3 install.py install --agent codex --profile PROFILE_PATH`. Use the absolute path to the temporary local profile. Omit `--profile` entirely for an update or reinstall that should retain the existing audience. For an explicitly requested reconfiguration, supply the new profile and add `--replace-audience`. The installer creates an isolated environment, installs the pinned dependencies, and verifies the skill at its installed path. If access to the skills folder is blocked, request the necessary write permission through the host agent. Keep all personalisation on the local machine and outside GitHub or external tools. Delete the temporary profile once the installation is verified.
5. Run `python3 install.py verify --agent codex`. Give the user the run prompt above and ask them to open a fresh chat if the current session has cached its skill list. To uninstall on request, run `python3 install.py uninstall --agent codex`. Substitute `--agent claude-code` on Claude Code throughout.

## Credits and licence

This skill was made by Alan Clark at [ClientLab](https://www.clientlab.io). ClientLab's files use the [MIT licence](LICENSE).

The installer fetches [yt-dlp 2026.12.6](https://pypi.org/project/yt-dlp/2026.12.6/) for discovery and [youtube-comment-downloader at commit `3f557bc`](https://github.com/egbertbouman/youtube-comment-downloader/tree/3f557bc8023d9e3ab9edda93bcd516ca2b33d3c1) for comments. Their packages retain their upstream licences. [yt-dlp licence and dependencies](https://github.com/yt-dlp/yt-dlp/blob/2026.12.06/THIRD_PARTY_LICENSES.txt), [youtube-comment-downloader MIT licence](https://github.com/egbertbouman/youtube-comment-downloader/blob/3f557bc8023d9e3ab9edda93bcd516ca2b33d3c1/LICENSE)
