# BatchwiseLab

**Bulk listing management for Etsy sellers.** Change hundreds of listings at once, check every change before it goes live, and send it to Etsy in one go.

BatchwiseLab started as a tool for one shop, TheLeopardsPrints, which sells about 450 wall-art prints and digital downloads. On Etsy, changing the price of every A3 print, or adding a line to every description, means opening each listing one by one. BatchwiseLab makes that a single job.

It comes in two forms that share the same engine:

- **A website**, at [batchwiselab.com](https://batchwiselab.com), that works on a computer or a phone.
- **A desktop app** for Windows and Mac, where sellers edit their listings in a spreadsheet (Excel, Google Sheets or Numbers).

---

## What it does

**My Shop.** Every listing in one table, in every state: live, draft, hidden, expired and sold out. Find, sort and select listings, then change prices, stock, tags, titles, descriptions or sections across all of them at once. Open one listing to edit just that one, or to add photos.

**Review Changes.** Every change waits here until the seller sends it. It shows the old value next to the new one, and flags anything Etsy would refuse (a title that's too long, too many tags, a price under £0.20) before anything is sent.

**Add Listings.** New listings, made either from scratch or by copying an existing listing's sizes, prices, delivery and print partner. They're always created as drafts, so the seller checks each one and publishes it on Etsy.

**History.** What was sent, what was skipped and why, and the backups kept from each download.

**Library.** Stores the seller's own artwork, design files, text and fonts exactly as they were added. Print-sized pictures are shrunk before they're used as listing photos, so the full-size print file never goes on Etsy.

**Design Studio.** Makes artwork and listing text with the seller's own AI account: OpenRouter, OpenAI, Google Gemini or Claude. The seller pays the AI company directly and chooses what to keep.

**Coming next.** Trends, to show what buyers are searching for, and Orders, to send orders straight to a print partner.

---

## How it keeps a shop safe

- **Nothing is sent without asking.** Every change is shown first, and only goes to Etsy when the seller presses Send.
- **Newer changes are never overwritten.** Just before sending, it checks the listing on Etsy. If something was changed there since the download, that listing is skipped and the seller is told why.
- **Everything is backed up and logged.** A backup is saved with each download and kept for 30 days, and every change sent is recorded.
- **New listings start as drafts**, so a person checks each one before it goes live, as Etsy asks.
- **Deleting needs typed confirmation**, for example `DELETE 12`.

---

## Built within Etsy's rules

BatchwiseLab uses Etsy's official API and follows its terms:

- It only works on the seller's own shop, with their permission.
- Listings are never shown once they're 6 hours old; it fetches a fresh copy first.
- It never collects other shops' sales, and never uses Etsy data for analytics, trends or AI training.
- There's a written plan for telling Etsy within 24 hours if data is ever exposed.

What it stores and why is set out in the [privacy page](https://batchwiselab.com/privacy).

---

## Where it is now

- **The website runs a practice shop** of 447 pretend listings, so it can be tried safely. Nothing it does touches a real Etsy shop.
- **It hasn't yet been connected to a real shop.** It's built against a detailed copy of how Etsy's API behaves, and the first real connection is the next step.
- Design Studio hasn't yet been tried with a real AI account.

---

## More detail

- [User guide](docs/guide.md): how to use the app and the spreadsheets, step by step.
- [Maintaining the tool](docs/maintaining.md): running, testing, building and hosting it.
- [Data breach plan](docs/data-breach-plan.md)

---

This is private software. It isn't open source, and no licence is granted to use, copy or share it.

The term 'Etsy' is a trademark of Etsy, Inc. This Application uses Etsy's API, but is not endorsed or certified by Etsy.
