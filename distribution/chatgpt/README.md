# ChatGPT app directory package

What OpenAI's plugin portal (platform.openai.com/plugins, "With MCP") takes to
list MapleStats in the ChatGPT app directory. Requirements were read from
OpenAI's [submission](https://developers.openai.com/plugins/deploy/submission),
[review](https://developers.openai.com/plugins/deploy/app-review) and
[packaging](https://developers.openai.com/plugins/build/plugins) pages on
2026-11-07.

**Resubmission.** OpenAI refused v0.9.0 on 2026-12-24 under
[guideline 6.2b](https://developers.openai.com/plugins/plugin-guidelines): `call_tool` could
run operations the reviewer had not seen. The package now points to
`https://mcp.maplestats.danielstats.io/chatgpt/full/mcp`, which lists all 563 tools under
their own names, about 85,000 tokens ([`chatgpt.py`](../../src/maplestats_mcp/chatgpt.py)).
`plan_query` says which to call and `read_tool_guide` gives one tool's whole description;
neither runs anything, and `reproduce_workbook` only writes rows it is given.

The portal does not let an existing listing change its server address (2026-12-26), so this is
a second listing, with the package name `maplestats-canada`. Its scan read all 563 tools with
no blocking finding.

**Short list.** `/chatgpt/mcp` still serves 37 tools, the fallback if OpenAI or ChatGPT
cannot take the long list.

| File | What it is |
|---|---|
| `plugin.json` | Listing (`extensions.com.openai.interface`) and review test cases (`extensions.com.openai.review`). No `version` and an empty `demo_recording_url`: the build fills both. |
| `mcp.json` | The hosted server, `streamable-http`, auth `none`. |
| `build_zip.py` | Writes `build/chatgpt/maplestats-chatgpt-<version>.zip`: the two JSON files at the root and `site/assets/icon-512.png` as `assets/logo.png`. |
| `check_test_cases.py` | Runs each test case's tool calls against the live server and fails on any case that would not pass. |
| `DEMO_VIDEO_SCRIPT.md` | Shot list and narration for the review video. |

`tests/test_chatgpt_profile.py` checks that the profile runs only what it lists, and that
results and errors name no other tool.
`.github/workflows/chatgpt.yml` runs the test cases against the real publishers on every
pull request that changes them. `tests/test_chatgpt_plugin.py` checks the field limits, the 5 + 3 test cases
and the ZIP layout without the network.

## Steps

1. `uv run python distribution/chatgpt/check_test_cases.py` (all eight PASS).
2. Record the video again: the first one shows the three old tools. Record it from `DEMO_VIDEO_SCRIPT.md`; host it unlisted.
3. `uv run python distribution/chatgpt/build_zip.py --demo-url <video URL>`. Add `--version <x.y.z>` when the
   portal already holds this version.
4. In the portal: verify the organization's identity (individual) first, then
   upload the ZIP, add the server, and copy the domain-verification token.
5. Set the token as `MAPLE_OPENAI_APPS_CHALLENGE` on the Azure app; check
   `https://mcp.maplestats.danielstats.io/.well-known/openai-apps-challenge`
   returns exactly the token, then finish the challenge in the portal.
6. Scan tools, review the form and submit. The category must be one of OpenAI's
   supported titles (`Data & Analytics` here; `Research` is not one, the portal
   rejects it), and the release notes ride in the ZIP under
   `extensions.com.openai.publication.release_notes`.
