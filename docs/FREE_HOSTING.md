# Putting Growth Lens online for free

**Recommendation:** host the demo on Render's free plan, with names and passwords, and don't add a payment card. Render's pages say that without a card it suspends services that pass the free limits. It bills the extra only when a card is on file.

This is for the made-up demo company only. Real retailer data should not go on a free public host.

The demo is online at `https://growth-lens-web.onrender.com`. Limits below were read from each provider's own pages on 23 December 2026 and can change.

## Why Render

| Option | Memory | Card needed | Main problem |
|---|---|---|---|
| **Render free** | 512 MB for each service | Not mentioned for free services | Sleeps after 15 minutes idle, slow processor |
| Google Cloud Run | You choose, up to 32 GB | Yes | Extra use is billed, and its pages describe no hard spending cap |
| Oracle Always Free | 12 GB | Not checked | You run the whole server yourself, and idle ones can be taken back |
| Hugging Face Spaces | 16 GB | Not stated | This type of app needs their $9 a month plan |
| A tunnel to your Mac | Your Mac's | No | Works only while the Mac is on, and the free address changes each time |

If Render turns out too slow, Cloud Run is the fallback. It has enough memory, but it needs a card and has some risk of a bill.

## Will it fit?

**Yes: go.** Tested on 24 December 2026 on three GitHub machines, with 512 MB and a tenth of a processor for each server, as on Render's free plan. Every page, all four decks and the report worked.

| | Fastest to slowest machine | Limit |
|---|---|---|
| Most memory used by the API | 420 to 423 MB | 512 MB |
| Most memory used by the web server | 223 to 229 MB | 512 MB |
| Home page, first time after a start | 3 to 7 s | 30 s |
| Other pages | 1 to 3 s | 30 s |
| What-if on the planner | 5 to 9 s | 30 s |
| Buyer deck | 9 to 17 s | 30 s |
| Weekly report | 14 to 23 s | 30 s |
| API ready after a start | 22 to 39 s | none set |

- **This is a stand-in for Render, not Render itself.** GitHub's machines vary: an earlier one was slower than these three. On one like it the report could pass 30 seconds. The app would still finish it, because the web server now waits up to two minutes.
- **Only one person was using it.** Heavy work, such as decks and reports, runs one at a time, so a second person waits their turn.

`scripts/free_host_test.sh` is the test. GitHub runs it on every push.

## What visitors will notice

- After 15 quiet minutes the app sleeps. Waking both services took 77 seconds when tried.
- Uploads, tags, saved reports and the activity log are lost whenever it sleeps, restarts or updates. The demo data and accounts come back.
- The free allowance is 750 running hours a month, shared by both services. That is about 375 hours of use. Don't use a "keep awake" service: it would run out mid-month and suspend the app.

## Step 1: Prepare the app (done)

| Change | Why |
|---|---|
| The database is limited to 160 MB and one thread | To fit in 512 MB |
| The promotion model and each page's first answers are worked out during the build | So pages open in seconds |
| Heavy work runs one at a time | Two at once ran out of memory |
| `GL_PUBLIC_DEMO` is on in `render.yaml` | The API refuses to start without sign-in and its key, or with a real company's data |
| Wrong passwords are counted per visitor | Five wrong ones lock that visitor out of that name for 15 minutes. Fifty on one name lock it for everybody |
| Files can't be loaded | So nobody puts real data on a public host |
| A "waking up" notice waits for the server | Otherwise the first visitor sees an error |
| The API's own documentation page is hidden | It lists every address to anyone |
| Deploys happen only when asked | The free plan includes 500 build minutes a month |

## Step 2: Create the accounts (done)

Passwords never go through chat or GitHub. This asks for one, and saves only a scrambled version in a file on your Mac:

```bash
GL_USERS_FILE=~/growth-lens-accounts/users.json .venv/bin/python -m growthlens.auth add yourname --role admin
```

Repeat for each person, with `--role viewer` for most. Viewers can see every page and ask questions. Building decks and reports needs `analyst`. Only you need `admin`.

## Step 3: Put it on Render (done)

1. Sign up at render.com. Choose the free Hobby workspace and skip the payment card. If it insists on one, stop and decide again.
2. Merge the branch first. Don't connect GitHub: the repository is public, so Render needs no access to it.
3. Create a Blueprint from the repository's public address. It reads `render.yaml` and makes two free services. The keys are generated for you.
4. It asks for one setting, `API_URL`. Enter `https://growth-lens-api.onrender.com`.
5. On the API service, add a secret file named `users.json`, paste in the file from step 2, and deploy the API again.
6. Compare the API service's real address with the one you entered. Render may add letters to it if the name is taken. If it differs, correct `API_URL` on the web service and deploy the web service again.

## Step 4: Check it before sharing (Claude's checks done)

Tried on the live site on 24 December 2026:

| Check | Result |
|---|---|
| Without signing in | Every page leads to the sign-in page, and the API refuses, also at its own address |
| A viewer builds decks, loads files or reads the activity log | Refused, like every other restricted action tried |
| Wrong passwords | Lock only the visitor typing them: a second address could still try the same name |
| A visitor who sends a made-up address | Still locked. This failed at first. The web server now reads the visitor's address from `cf-connecting-ip` (`GL_CLIENT_IP_HEADER` in `render.yaml`), which visitors can't set on Render |
| Waking up | It slept after about 15 quiet minutes. The sign-in page came back in 14 seconds, and the rest after 77 |
| Accounts after sleeping | Still there, and a person who was signed in stayed signed in |

Still to do: the owner looks at it on a real phone.

Then send people the address, `https://growth-lens-web.onrender.com`, and give each person their password separately.

## Afterwards

| To do this | Do this |
|---|---|
| Add or remove a person, or change a password | Run the command in step 2 (`add`, `remove`, `passwd`), replace the secret file, and deploy again |
| Update the app | Merge the change, wait for GitHub's checks, then press Manual Deploy on both services. Render doesn't pick up changes by itself |
| Change a setting in `render.yaml` | Merge the change, then press Manual sync on the blueprint and approve it |
| Sign everyone out | Change `GL_SESSION_SECRET` and deploy again |
| Take it offline | Suspend or delete both services in Render |

Once a month, look at the hours and bandwidth used in Render. The free plan includes 5 GB of traffic.

## When free stops being enough

Move to a paid server if people complain about waking, or if uploads and tags need to survive. Render's 2 GB server is $25 a month, and storage is $0.25 per GB. Real company data also needs its owner's permission and a private setup.

## Sources

[Render free plan](https://render.com/docs/free), [Render prices](https://render.com/pricing), [Render settings and secret files](https://render.com/docs/configure-environment-variables), [Cloud Run prices](https://cloud.google.com/run/pricing), [Google free tier](https://docs.cloud.google.com/free/docs/free-cloud-features), [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview), [Cloudflare quick tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
