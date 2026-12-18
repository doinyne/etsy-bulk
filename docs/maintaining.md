# Maintaining the tool

Notes for whoever looks after the tool: running it from Python, testing, building the app and running the website.

Without the packaged app, you can run it from Python 3. Install with `pip install -r requirements.txt`, then:

```
python etsy_bulk.py                 # the same menu as the app
python etsy_bulk.py auth | export | apply [--go] | create [--go] | delete [--go]
```

When run this way, the files live next to `etsy_bulk.py` rather than in Documents.

- **Tests:** `pip install -r requirements-dev.txt`, then `python -m pytest -q`. They run against a pretend Etsy shop (`tests/fake_etsy.py`), so you don't need a real shop.
- **Try it by hand:** `python tests/demo_shop.py export` (or any command) uses a 447-listing pretend shop in `demo/`.
- **Build the app:** `python build.py` builds for the computer you run it on, and writes a zip to `dist/`. To build the Windows and Mac versions, use the GitHub Actions workflow in `.github/workflows/build.yml`.

## Running BatchwiseLab

```
python etsy_web.py            # your real shop
python etsy_web.py --demo     # a pretend 447-listing shop, safe to play with
```

It opens in your browser and only answers to your own computer. The pretend shop is kept in `demo/`; use `--demo-folder PATH` to keep it somewhere else.

**On a simulated iPhone** (needs a Mac with Xcode):

```
python tools/iphone.py                        # the pretend shop on an iPhone 18 Pro
python tools/iphone.py --list                 # the phones you can choose from
python tools/iphone.py --device "iPhone 17"   # a different one
```

Add `--real` to use your real shop.

## Putting BatchwiseLab online (Google Cloud)

This puts BatchwiseLab on a small Google Cloud server, so you can use it on your phone anywhere. It has https and a password, and **it runs the pretend shop only**. Using a real shop there needs more work first, because Etsy's sign-in sends you back to `localhost`.

You need the `gcloud` command, signed in, and a Google Cloud project with billing turned on. Then run:

```
GCP_ACCOUNT=you@example.com tools/gcp/deploy.sh PROJECT_ID
```

- **First time:** it asks you to choose a password, creates the server, and prints the address to open on your phone. The address is `batchwiselab.com`, which must already point at the server (an A record, "DNS only" in Cloudflare). To use a free `sslip.io` address instead, put `DOMAIN=` in front of the command.
- **To update:** run the same command again. It sends your last commit, so commit your changes first. Merging on GitHub doesn't update the server.
- **`GCP_ACCOUNT`** picks which Google account to use. Without it, `gcloud` uses its current default, which might be a work account.
- **Logging on:** you stay logged on for 30 days, including through updates and restarts. Start has **Log Off** in place of Shut Down. Five wrong passwords lock that visitor out for 15 minutes.
- **To change the password:** delete `~/.config/leopardos/password.json` and deploy again. This logs everyone off.
- **Cost:** the server is the free-tier size (e2-micro), but Google may charge about $3.65 a month for its public address. Check your billing report.
- **To remove it all:** delete the Google Cloud project. If the project has other things in it, delete only the `leopardos` server, its `leopardos-ip` address and the `leopardos-web` firewall rule.
