# ClientLab YouTube Audience Intelligence

A free research skill by Alan Clark, founder of [ClientLab](https://www.clientlab.io).

Pick a YouTube creator who already attracts the people you want to reach. Give your AI the channel and tell it how many of the latest videos to analyse. If you ask for 30, it goes to the channel and gathers the comments and replies it can retrieve from those 30 videos.

Your AI turns the comments into a voice-of-customer report for copywriting, messaging, positioning, offer development and content planning. It explains what people want, what they want to avoid and why. It also pulls out their exact words, shows which findings have the strongest support and turns those findings into marketing hypotheses and specific content ideas.

## Install

Paste this into a local Codex or Claude Code chat.

> Install ClientLab YouTube Audience Intelligence from https://github.com/alan-clark-git/clientlab-youtube-audience-intelligence. Fetch the current repository and read README.md from that copy before asking me the A/B setup question. Then install and verify the skill for this agent.

During setup, choose whether to include all experience levels or exclude complete beginners. Your agent installs one skill, `youtube-audience-intelligence`, with its own Python environment. Allow downloads and access to your personal skills folder if your agent asks.

## Run

> Run YouTube Audience Intelligence on @ExampleChannel's latest 30 videos.

You can also give the agent a channel name or link. It will ask which channel you mean if the name is ambiguous. Start a fresh chat if the skill has just been installed and does not appear yet. You can also invoke it as `$youtube-audience-intelligence` in Codex or `/youtube-audience-intelligence` in Claude Code.

Each run gets its own visible folder under `YouTube Audience Research` in your project. Open `voice-of-customer-report.md` for the report and `comments.md` to read the collected comments. Row references in the report point back to the original wording. The same folder holds the raw `comments.jsonl`, the video manifest and the batch notes.

## Change, update or uninstall

To update an installed skill, paste this into Codex or Claude Code.

> Update my installed ClientLab YouTube Audience Intelligence skill from https://github.com/alan-clark-git/clientlab-youtube-audience-intelligence. Fetch the latest files, read README.md from that copy and follow its update instructions. Keep my saved A/B choice and verify the updated skill.

- **Change the filter.** Ask your agent to include all experience levels or exclude complete beginners. It installs the matching template.
- **Update.** The installer updates your existing skill in place. If you installed the original version, your agent will ask the A/B question once.
- **Uninstall.** Ask your agent to uninstall this skill from the agent you use. Research runs stay in the working folders where you created them.

## Requirements and limits

- Use local Codex or Claude Code with shell access, Python 3.11 or newer, `venv` and `pip`. Installation needs access to GitHub and PyPI. Research needs access to YouTube.
- The collector takes the first distinct video entries in the order YouTube returns for the channel's Videos tab. It uses that order as “latest” and does not fetch the separate Shorts or Live tabs.
- Deleted, hidden, disabled or inaccessible comments may be unavailable. A failed video, short listing or interrupted pagination is reported in the run manifest and, where applicable, the report. The dataset contains the rows the downloader retrieved, with optional metadata only where available. Parsed publication timestamps are estimates.
- Research files and your filter choice live on your machine. The agent you already use reads the research to write the report under that agent's data settings. The skill needs no separate AI service or API key. Keep research files out of version control.
- Clean installs into both skill directory layouts and discovery in the Codex client were checked on macOS with Python 3.13. Windows, Linux and the Claude Code client were not exercised.

## Installation instructions for Codex and Claude Code

1. Fetch this repository into a temporary local working area. A Git checkout or GitHub source archive works. Read `README.md` from that copy before asking any setup questions. Use the host running the user's local agent. Select `--agent codex` for Codex or `--agent claude-code` for Claude Code. Verify a Python 3.11+ interpreter that supports `venv` and `ensurepip`. On macOS use `python3` from [Python.org](https://www.python.org/downloads/macos/) or Homebrew. On Windows try `py -3` or `python` from [Python.org](https://www.python.org/downloads/windows/) or the user's package manager. On Linux use the distribution's Python and venv support, such as `python3` and `python3-venv` on Debian or Ubuntu. Guide the user if a prerequisite is missing. Use standard user-level installation where available and request permissions only for the blocked operation.
2. Run `python3 install.py status --agent codex`, substituting the interpreter and agent as needed. [Codex user skills](https://developers.openai.com/api/reference/cli) go in `~/.agents/skills/` and [Claude Code personal skills](https://code.claude.com/docs/en/skills) go in `~/.claude/skills/`.
3. If status returns a `setup_question`, ask it verbatim before installing. It returns this question for fresh installs and migrations.

   > Before we set up your skill, let's establish whether you want to filter out comments from complete beginners.
   >
   > For example, if your business targets business owners already generating $50,000 per month, you probably don't want insights from people who haven't started a business yet.
   >
   > **Whose comments would you like to analyse?**
   >
   > A. All experience levels (recommended default).
   >
   > B. Exclude complete beginners.
   >
   > Please select A or B.

   If the user selects A, install [`templates/SKILL.all-experience.md`](templates/SKILL.all-experience.md) as `SKILL.md`. If the user selects B, install [`templates/SKILL.exclude-beginners.md`](templates/SKILL.exclude-beginners.md) as `SKILL.md`. Copy the selected template unchanged. Do not ask for a target audience description or additional audience qualifications.
4. Run `python3 install.py install --agent codex --template A` for option A, or pass `--template B` for option B. For an update with a saved choice, omit `--template`. Pass a new choice only when the user asks to change the filter. The installer sets up the isolated environment and checks the installed skill. If the skills folder is blocked, request write access through the host agent.
5. Run `python3 install.py verify --agent codex`. Give the user the run prompt above and ask them to open a fresh chat if the current session has cached its skill list. To uninstall on request, run `python3 install.py uninstall --agent codex`. Substitute `--agent claude-code` on Claude Code throughout.

## Credits and licence

This skill was made by Alan Clark at [ClientLab](https://www.clientlab.io). ClientLab's files use the [MIT licence](LICENSE).

The installer fetches [yt-dlp 2026.12.6](https://pypi.org/project/yt-dlp/2026.12.6/) for discovery and [youtube-comment-downloader at commit `3f557bc`](https://github.com/egbertbouman/youtube-comment-downloader/tree/3f557bc8023d9e3ab9edda93bcd516ca2b33d3c1) for comments. Their packages retain their upstream licences. [yt-dlp licence and dependencies](https://github.com/yt-dlp/yt-dlp/blob/2026.12.06/THIRD_PARTY_LICENSES.txt), [youtube-comment-downloader MIT licence](https://github.com/egbertbouman/youtube-comment-downloader/blob/3f557bc8023d9e3ab9edda93bcd516ca2b33d3c1/LICENSE)
