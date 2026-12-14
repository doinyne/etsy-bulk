# Frontend design brief: Etsy listing manager

## 1. What the product is
A web app for Etsy sellers to manage hundreds of listings at once: bulk create, edit and delete. Today the same job takes hours in Etsy's own Shop Manager, one listing at a time.

- **First user:** the owner of TheLeopardsPrints, an Etsy shop with about 447 wall-art prints (animals, botanical, Japandi, coastal, retro). Prints come in several sizes, made and shipped by a print partner. There are also digital downloads.
- **Later users:** other Etsy sellers, including non-technical ones. Design for someone in their 70s who has never used a tool like this.

The backend already exists as a Python tool that talks to the Etsy API. This brief is for the interface on top of it.

## 2. Design principles
1. **Nothing changes on Etsy without a preview.** Every change goes through the same flow: edit, then **Review changes**, then **Send to Etsy**. The review screen shows each change as before → after.
2. **Plain English, no jargon.** Use "price" not "offering", "sizes" not "variations/properties", "hidden" not "inactive", "draft" not "readiness state".
3. **Large and calm.** 16 px body text minimum, generous spacing, one main action per screen, high contrast, readable on a laptop and usable on a tablet.
4. **Safe by default.** Deleting is rare, red and confirmed by typing. Offer "Hide instead" every time.
5. **Spreadsheet power without a spreadsheet.** Sort, filter, multi-select and edit in a table, plus bulk actions for many listings at once.
6. **Show progress and results.** Long jobs (downloading 447 listings, sending 200 changes) need a progress bar, then a clear summary: X succeeded, Y failed, and why, in plain words.

## 3. Navigation
Sidebar or top nav:
- **Listings** (main screen)
- **Add listings**
- **Review changes** (with a badge for the number of pending changes)
- **History** (past syncs and backups)
- **Settings** (Etsy connection, shop defaults)
- *Coming later, shown greyed with a "Soon" tag:* **Trends** (what's selling), **Design studio** (AI designs), **Orders** (print-partner orders)

## 4. Screens

### 4.1 Connect Etsy (first run)
- Welcome line, one big **Connect my Etsy shop** button (it opens Etsy's sign-in, then returns).
- After connecting: "Downloading your 447 listings…" with a progress bar (about 2 minutes), then go to Listings.
- Connection status shown in Settings, with a **Reconnect** option if the sign-in expires.

### 4.2 Listings (home)
A table of every listing.

| Column | Notes |
|---|---|
| Checkbox | multi-select |
| Photo | thumbnail |
| Title | max 140 characters |
| Section | e.g. "Animal Wall Art" |
| Status | Live / Draft / Hidden / Expired / Sold out, as a coloured chip |
| Price | one price, or a range if sizes differ, e.g. "£15 – £35" |
| Sizes | count, e.g. "4 sizes" |
| Stock | total quantity |
| Tags | count out of 13, e.g. "11/13" |
| Changed | a dot if the row has unsent edits |

- **Top bar:** search box, filters (status, section, price range, "missing tags", "has unsent changes"), the "Last synced 10 minutes ago" time and a **Refresh from Etsy** button.
- **Click a row:** opens the listing editor (4.3) as a side panel.
- **Select rows:** a bulk action bar appears (4.4).
- **Inline edits:** title and price can be edited directly in the table.

### 4.3 Listing editor (side panel)
- **Details tab:** title (with a live character counter, /140), description (large text area), tags (chip input with a /13 counter; each tag max 20 characters, with a red warning if over), materials (chips), section (dropdown), status (Live / Hidden), auto-renew (toggle), shipping profile (dropdown).
- **Sizes & prices tab:** one row per size or option, e.g. "Size: A4", "Size: A3 | Frame: Black". Each row has price (£, minimum £0.20), quantity (0–999), SKU and On/Off. Sizes can't be added or removed here; a note says "Add new sizes on Etsy".
- **Read-only info:** listing ID, Etsy link, type (physical/digital), category, who made it, when made.
- **Buttons:** **Save** keeps the changes pending, not yet sent. **Discard changes**.

### 4.4 Bulk actions (on selected listings)
- Change price by a % or a fixed amount, per size (e.g. "A3 sizes +10%"), with rounding options (to .99, .00).
- Find and replace in titles, descriptions or tags.
- Add tags or remove tags (respecting the 13-tag limit, with a warning for listings that would go over).
- Append or prepend text to descriptions.
- Move to section.
- Set stock quantity.
- Hide / make live. Making a listing live has a note: "Etsy charges its listing fee".
- Delete (danger zone, see 4.7).

Every bulk action shows a preview, e.g. "This will change 38 listings", with sample before → after, then adds the changes to the pending list.

### 4.5 Review changes
The most important screen.
- Grouped by listing. Each change shows field: old value → new value, with long text diffs collapsed.
- A summary at the top, e.g. "52 listings, 140 changes. 3 problems".
- **Problems section** (rows that will be skipped), with plain reasons and a **Fix** link. For example: "Title is 152 characters (Etsy max is 140)", "Tag 'japanese woodblock print art' is over 20 characters", "Section 'Xmas' doesn't exist in your shop".
- A per-item checkbox to leave a change out, and **Discard all**.
- A big **Send 140 changes to Etsy** button, then a progress bar, then results: succeeded and failed, each failure with its reason and a **Retry** button.
- A safety message appears when it applies: "2 listings were changed on Etsy since you last refreshed. We skipped them so your newer edits aren't overwritten. Refresh and redo them."

### 4.6 Add listings
Creates new listings as **drafts**, which are free until published.
1. **Pick a template listing:** search your shop for an existing listing whose sizes, prices, shipping and print partner should be copied. Show a card with its photo and sizes.
2. **Add new items:** drag in a folder of images, or add rows one by one. Each item has a title, description, tags, section (defaults to the template's), and photos (drag to reorder; the first is the main photo, max 20).
3. **Check:** a validation summary, the same as Review changes.
4. **Create drafts:** progress, then results with links. Then "Review your drafts and publish them" opens Listings filtered to Drafts.

Note on the screen: Etsy requires a person to check each listing, so drafts are published from Listings, not automatically.

### 4.7 Delete
- Opened only from bulk actions.
- A modal lists the titles being deleted, with the warning "This can't be undone on Etsy." Offers **Hide instead** (recommended) or, to continue, typing `DELETE 12` to enable the red **Delete permanently** button.

### 4.8 History
- A list of every sync: date, action (Refresh / Send changes / Create drafts / Delete), counts, success and failure.
- Click an entry for the detailed log.
- **Backups:** each refresh saves a snapshot. A view shows a listing's old values with a **Restore these values** button, which stages them as pending changes.

### 4.9 Settings
Etsy connection (shop name, connected since, Disconnect / Reconnect), currency display, default rounding for bulk price changes, theme (light/dark), text size (Normal / Large).

## 5. Data the frontend works with
- **Listing:** listing_id, url, state (active/draft/inactive/expired/sold_out), title, description, tags[], materials[], section, should_auto_renew, shipping_profile_id, type (physical/download), taxonomy_id, who_made, when_made, images[].
- **Variation (one per size or option):** listing_id, variation label (e.g. "Size: A3 | Frame: Black"), sku, price (GBP, 2 decimal places), quantity, is_enabled.
- **Pending change:** listing_id, field, old value, new value, a problem message if invalid.
- **Sync log entry:** time, action, listing_id, result (ok/failed), detail.

## 6. Etsy limits to enforce in the UI
- Title ≤ 140 characters.
- Up to 13 tags, each ≤ 20 characters.
- Price ≥ £0.20.
- Quantity 0–999.
- Up to 20 photos.
- Sections must already exist in the shop.
- Sizes and options can't be added or removed through this app.
- Status can only be set to Live or Hidden. Drafts become Live on publish, which charges Etsy's listing fee.

## 7. Look and feel
Calm and trustworthy, suited to a creative small business. A warm neutral background with one accent colour; the shop's name is "Leopard", so an optional amber/ochre accent fits. Rounded cards, clear chips for status, plenty of white space. Avoid dense dashboards and tiny icons without labels. Accessible to WCAG AA contrast, fully keyboard-usable, with visible focus states.

## 8. Deliverables wanted from the design agent
1. Designs for screens 4.1–4.9, desktop first, plus a tablet layout for Listings and Review changes.
2. Empty, loading, error and success states for: Listings, Review changes, Add listings.
3. A small component set: table, chips, side panel, bulk action bar, modal, progress bar, toast, validation message.
4. Placeholder screens for the "Soon" sections (Trends, Design studio, Orders), each one line on what it will do.
