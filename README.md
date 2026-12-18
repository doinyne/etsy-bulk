# Etsy Bulk Tool for TheLeopardsPrints

This tool lets you edit all your listings in a spreadsheet and send the changes to Etsy in one go. It can also create new listings from a spreadsheet.

You can change:
- **Listing details:** titles, descriptions, tags, materials, section, active/inactive, auto-renew, shipping profile.
- **Prices, quantities and SKUs** for every size or option.
- **New listings:** a title, description, tags and photos per row. Everything else (sizes, prices, shipping, processing time, production partner) is copied from one of your existing listings, which acts as the template.

Before anything is sent to Etsy, the tool shows you exactly what will change and asks you first. It also saves a backup each time you download your shop.

---

## One-time setup (about 15 minutes)

### 1. Open the app
Unzip the file you were sent, then double-click **Etsy Bulk Tool**. A window opens with a numbered menu. To choose something, type its number and press Enter.

The first time, your computer may warn you. That's because the app isn't from an app store.
- **Windows:** if you see "Windows protected your PC", click **More info**, then **Run anyway**.
- **Mac:** if it says the app "can't be opened", go to **System Settings → Privacy & Security**, scroll down and click **Open Anyway**. Then double-click the app again.

### 2. Register a free Etsy developer app
This gives the tool permission to talk to Etsy. Only you can use it, on your own shop.
1. Go to **https://www.etsy.com/developers/register** while signed in to your shop account.
2. Choose **Seller App**, the tier for tools used only on your own shop; it's approved fastest. Fill in a name (e.g. "Leopards Prints Bulk Tool") and a short description.
3. When the app is created, open **Your Apps** to find its **Keystring** and **Shared Secret**.
4. In the app's settings, add this **Callback URL**:
   `http://localhost:3003/oauth/redirect`

New apps sometimes have to wait for Etsy to approve them before they work. If signing in fails with an error about the app, wait for approval and try again.

### 3. Give the tool your keys
The first time you open the tool, it asks for your **Keystring** and **Shared Secret**. Paste each one and press Enter. (To change them later, choose **7**.)

### 4. Sign in
Choose **1  Sign in to Etsy**. Your browser opens Etsy. Click **Allow access**, then go back to the tool's window.

Your keys and sign-in are saved in the tool's folder. **Keep that folder private**, because those files give access to your shop.

---

## Everyday use

### Step 1: Download your shop
Choose **2  Download my shop into spreadsheets**. This takes about 2 minutes for 447 listings. The files go into **Documents → Etsy Bulk Tool**. Choose **6** to open that folder.

| File | One row per… | Edit these columns |
|---|---|---|
| `listings.csv` | listing | title, description, tags, materials, section, state, should_auto_renew, shipping_profile_id |
| `variations.csv` | size/option of each listing | price, quantity, sku, is_enabled |

Open the files in Excel, Google Sheets or Numbers. **Save them back as CSV with the same file names.**

Rules:
- **Don't edit `listing_id` or `variation`.** That's how the tool knows which listing and size each row is.
- **Tags:** separate them with commas. Etsy allows up to 13 tags, each up to 20 characters. The tool checks this for you.
- **Section:** type the section name exactly as it appears in your shop (e.g. `Animal Wall Art`). To use a new section, create it on Etsy first.
- **State:** `active` or `inactive`. Setting a draft to active publishes it, and Etsy charges its listing fee.
- **One price for all sizes:** if a listing uses the same price for every size on Etsy, give every size of it the same price. Otherwise the tool skips it, because Etsy would refuse. The same goes for quantity and SKU.
- To add or remove sizes, do it on Etsy. This tool changes the price and stock of the sizes that already exist.

Handy spreadsheet tricks:
- **Raise every A3 price by 10%:** filter `variations.csv` to `Size: A3`, then use a formula like `=ROUND(E2*1.1,2)` and paste the results over the price column as values.
- **Add a phrase to every description:** in a spare column, use `=D2 & CHAR(10) & CHAR(10) & "Printed on 260gsm paper."`, then paste the results over the description column as values.
- **Find and replace** works across all titles or tags at once.

### Step 2: Send your edits
Choose **3  Send my spreadsheet edits to Etsy**. The tool lists every change it found, and any rows it will skip with the reason. Nothing has been sent yet at this point.

If it looks right, type **yes** and press Enter. To stop, just press Enter.

Every update is recorded in the `logs` folder. **Download your shop again (option 2) before your next batch of edits**, so the tool compares against what's on Etsy now. Edits you haven't sent are kept. If Etsy has a newer value for something you edited, the tool asks which one to use before sending. To throw your edits away instead, delete `listings.csv` and `variations.csv` before you download.

As a safety check, the tool won't overwrite a newer change. If a listing's prices, or a detail you're changing (such as its title), were changed on Etsy after your download, it skips that listing. If you run option 3 twice, changes that already went through aren't sent again.

---

## Creating new listings

1. Download your shop once (option 2), so the file `new_listings.csv` exists and the tool knows your sections.
2. Put your photos in a folder called `images` inside **Documents → Etsy Bulk Tool**.
3. Fill in one row per new print:

| column | example |
|---|---|
| template_listing_id | `1234567890` (an existing listing set up the way you want: same sizes, prices and shipping) |
| title | `Fox in Snow Japanese Woodblock Style Wall Art Print` |
| description | the full description |
| tags | `fox print, japandi art, woodblock print` (leave blank to copy the template's tags) |
| section | `Animal Wall Art` (leave blank to copy the template's section) |
| images | `images/fox1.jpg|images/fox2.jpg|images/fox-room.jpg` (separate photos with `|`; the first one becomes the main photo) |

4. Choose **4  Create new listings**. The tool shows what it will create, then asks you to type **yes**.

New listings are created as **drafts**, so they cost nothing until you publish. Check them in **Shop Manager → Listings → Drafts**, then publish them there. Alternatively, set their `state` to `active` in `listings.csv` after your next download.

Note: for a **digital download** template, upload the download files to each new draft on Etsy yourself. The tool only copies the listing setup.

---

## Deleting listings

To hide a listing but keep it, set its `state` to `inactive` in `listings.csv` and send your edits (option 3). Only delete listings you're sure you won't need again.

1. Put one `listing_id` per row in `delete_listings.csv`. If the file doesn't exist yet, choosing option 5 creates it.
2. Choose **5  Delete the listings**. The tool lists them and asks you to type, for example, `DELETE 12` to confirm. Anything else cancels.

Deleted listings can't be restored on Etsy. Their full details stay in the `backups` folder for 30 days, so you could recreate one as a new listing.

---

## If something goes wrong
- **"Your Etsy sign-in has expired":** choose **1** to sign in again.
- **A row was skipped:** the reason is shown. Fix that row and send your edits again. Rows that already went through won't be sent twice.
- **To undo a change:** every download is saved in the `backups` folder for 30 days (the newest is always kept). The old values are there, and you can copy them back into the spreadsheet.
- **"Something unexpected went wrong":** send the `error_…` file from the `logs` folder to whoever set the tool up for you.
- **Weird characters in Excel:** open the file with Data → From Text/CSV and choose UTF-8.

---

## BatchwiseLab: the same tool with windows and buttons (preview)

BatchwiseLab does the same jobs as the spreadsheets, on a screen that looks like a 1990s computer. It works in a web browser, on a computer or a phone. It isn't part of the packaged app yet, so it has to be run from Python or from a server (both explained below).

### Finding your way around
The grey bar at the bottom holds the five everyday programs:
- **My Shop:** find, sort and select listings, then change prices, stock, tags or text, or move them to an existing section, all at once. Open a listing to edit just that one, or to see its photos and add more in the **Photos** tab.
- **Review Changes:** see every change before it goes to Etsy, then send it. A red number shows how many listings have unsent changes.
- **Add Listings:** make new draft listings. **Start from scratch** to write one yourself: photos, words, sizes and prices on one page, with your delivery and shop details already filled in. Or **copy one of your listings** to make several similar prints at once.
- **History:** what was sent, what went wrong, and your backups.
- **Control Panel:** your Etsy connection, the look, and sounds.

**Start** has everything else: the Library, your open windows, Help, About, and Shut Down. Trends and Orders are listed there too; they aren't ready yet, and each one says so when you open it. In the practice shop, Trends opens an early look with made-up example numbers.

**Library** keeps the files you print from: pictures, design files (PDF, PSD, AI and more), text and fonts, up to 200 MB each. They're stored exactly as you add them, in the `library` folder next to your spreadsheets. Open a picture to see how big it can be printed. In **Add Listings**, press **From Library** to use your pictures as listing photos: print-sized ones are sent as a smaller copy (2000 pixels on the short side), so the full-size print file never goes on Etsy. Keep your own copy of important artwork too.

The first time you open it, and whenever the terms of use change, BatchwiseLab asks you to accept them. For help, see **Contact us** in Help.

**Design Studio** makes artwork and text (sayings, poems, titles and listing descriptions) with your own AI account: OpenRouter (one account for dozens of AIs), OpenAI, Google Gemini, or any AI that works the same way as OpenAI's. You can connect **Claude** too, for text: it can't make pictures. **Start from a picture** changes one of your own pictures from the Library: press **More like this**, **New lettering**, **Dark version**, **New colours** or **Simpler**, or describe the change yourself. You can also press **Change with AI** on a picture in the Library. **Improve my words** turns a rough idea for a picture into a fuller description for you to check. Press **AI Accounts**, paste in a key from the company's website, describe a picture and save the ones you like to the Library. The company charges you directly for everything you make, so set a spending limit there. A ChatGPT, Gemini or Claude subscription usually isn't enough: you need a key, which is paid for separately. Keys are kept in `ai.json` next to your spreadsheets; never share that file. Accounts can't be connected on the shared website, only on your own computer. Etsy asks sellers to say when AI helped make an item.

Nothing goes to Etsy until you send it from Review Changes.

### On a phone
- Each window fills the screen, and the grey bar becomes six big buttons.
- Tap a listing to open it, or use the tick boxes to select several. **Select all** is just under the filters.
- To close a window, tap **Start**, then the X next to its name.
- In Safari, tap Share, then **Add to Home Screen**, to open BatchwiseLab full screen like an app.

### Changing the look
Go to Control Panel, then Display. **Standard** is the BatchwiseLab look, with a menu down the left. **Classic** is the grey 1990s desktop. In the standard look, **Colours** can be Light, Dark, or Match my device (follows your phone or computer's own setting).

---

## For whoever maintains the tool

Without the packaged app, you can run it from Python 3. Install with `pip install -r requirements.txt`, then:

```
python etsy_bulk.py                 # the same menu as the app
python etsy_bulk.py auth | export | apply [--go] | create [--go] | delete [--go]
```

When run this way, the files live next to `etsy_bulk.py` rather than in Documents.

- **Tests:** `pip install -r requirements-dev.txt`, then `python -m pytest -q`. They run against a pretend Etsy shop (`tests/fake_etsy.py`), so you don't need a real shop.
- **Try it by hand:** `python tests/demo_shop.py export` (or any command) uses a 447-listing pretend shop in `demo/`.
- **Build the app:** `python build.py` builds for the computer you run it on, and writes a zip to `dist/`. To build the Windows and Mac versions, use the GitHub Actions workflow in `.github/workflows/build.yml`.

### Running BatchwiseLab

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

### Putting BatchwiseLab online (Google Cloud)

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
