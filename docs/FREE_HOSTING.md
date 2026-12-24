# Putting Growth Lens online for free

**Recommendation:** host the demo on Render's free plan, with names and passwords, and don't add a payment card. Render's pages say that without a card it suspends services that pass the free limits. It bills the extra only when a card is on file.

This is for the made-up demo company only. Real retailer data should not go on a free public host.

Nothing here is online yet. Limits below were read from each provider's own pages on 23 December 2026 and can change.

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

Measured on a Mac with the demo data, not on Render:

| | Today | With the database limited to 160 MB |
|---|---|---|
| Most memory used by the API | 552 MB, too much | 473 MB, fits |
| Web server | 126 MB | unchanged |

- **Memory is tight.** The API has about 40 MB to spare, and Linux may use a different amount than a Mac.
- **The processor is slow.** A free service gets a tenth of a CPU. The promotion model takes 8.5 seconds of computing here, so expect well over a minute there. It has to be worked out while the app is being built, not when someone opens a page.

## What visitors will notice

- After 15 quiet minutes the app sleeps. Render says waking takes about a minute, and there are two services to wake.
- Uploads, tags, saved reports and the activity log are lost whenever it sleeps, restarts or updates. The demo data and accounts come back.
- The free allowance is 750 running hours a month, shared by both services. That is about 375 hours of use. Don't use a "keep awake" service: it would run out mid-month and suspend the app.

## Step 1: Prepare the app (Claude)

| Change | Why |
|---|---|
| Limit the database to 160 MB and one thread | To fit in 512 MB |
| Work out the promotion model during the build and save it | So the first page doesn't time out |
| Turn sign-in on in `render.yaml`, and refuse to start online without it | It is set to **off** today |
| Count wrong passwords per visitor | Online, all visitors share one address, so five wrong passwords by anyone would lock everyone out for 15 minutes |
| Add a setting that switches file uploads off | So nobody puts real data on a public host |
| Show "waking up" on the sign-in page and wait for the API | Otherwise the first visitor sees an error |
| Hide the API's own documentation page | It lists every address to anyone |
| Deploy only when asked | The free plan includes 500 build minutes a month |

**Go or no-go:** run the container in GitHub's checks with memory capped at 512 MB and a tenth of a CPU. Open every page, all four decks and the report. If it runs out of memory or a page takes over 30 seconds, stop and choose the fallback before creating any account.

## Step 2: Create the accounts (you)

Passwords never go through chat or GitHub. This asks for one, and saves only a scrambled version in a file on your Mac:

```bash
GL_USERS_FILE=~/growth-lens-accounts/users.json .venv/bin/python -m growthlens.auth add yourname --role admin
```

Repeat for each person, with `--role viewer` for most. Viewers can see every page and ask questions. Building decks and reports needs `analyst`. Only you need `admin`.

## Step 3: Put it on Render (you, with Claude guiding)

1. Sign up at render.com. Choose the free Hobby workspace and skip the payment card. If it insists on one, stop and decide again.
2. Connect GitHub and give access to the `growth-lens` repository only.
3. Create a Blueprint from the repository. It reads `render.yaml` and makes two free services.
4. Fill in the settings it asks for:

   | Setting | Service | Value |
   |---|---|---|
   | `GL_API_KEY` | both, the same | A long random value you generate |
   | `API_URL` | web | The API service's address |
   | `GL_USERS_FILE` | API | `/etc/secrets/users.json` |

5. On the API service, add a secret file named `users.json` and paste in the file from step 2.
6. Deploy the API first, then the web service. The web service needs the API's address when it is built.

## Step 4: Check it before sharing (Claude, then you)

- Without signing in, every page leads to the sign-in page and the API refuses.
- The API's own address refuses calls without the key.
- A viewer can't build decks, load files or read the activity log.
- Wrong passwords lock only the person typing them.
- After sleeping, it wakes, and accounts still work.
- You sign in and look at it on a phone.

Then send people the address, and give each person their password separately.

## Afterwards

| To do this | Do this |
|---|---|
| Add or remove a person, or change a password | Run the command in step 2 (`add`, `remove`, `passwd`), replace the secret file, and deploy again |
| Update the app | Merge the change, wait for GitHub's checks, then press Deploy on both services |
| Sign everyone out | Change `GL_SESSION_SECRET` and deploy again |
| Take it offline | Suspend or delete both services in Render |

Once a month, look at the hours and bandwidth used in Render. The free plan includes 5 GB of traffic.

## When free stops being enough

Move to a paid server if people complain about waking, or if uploads and tags need to survive. Render's 2 GB server is $25 a month, and storage is $0.25 per GB. Real company data also needs its owner's permission and a private setup.

## Sources

[Render free plan](https://render.com/docs/free), [Render prices](https://render.com/pricing), [Render settings and secret files](https://render.com/docs/configure-environment-variables), [Cloud Run prices](https://cloud.google.com/run/pricing), [Google free tier](https://docs.cloud.google.com/free/docs/free-cloud-features), [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview), [Cloudflare quick tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
