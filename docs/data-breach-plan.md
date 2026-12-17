# What to do if there's a data breach

A breach is when someone sees, changes, loses or takes information they shouldn't. Examples: a stolen laptop, a leaked password or key, a stranger in someone's shop, or a server that's been broken into. **Suspecting one is enough to start.**

Write down the time you found out. **You have 24 hours from then to tell Etsy and the seller** (Etsy API Terms, section 7).

## 1. Stop it (straight away)
- **Website:** turn the server off. This keeps everything on it for checking later:
  `gcloud compute instances stop leopardos --zone=us-east1-b --project=leopardos-4856 --account=YOUR-PERSONAL-GMAIL`
- **Etsy access:** ask the seller to remove BatchwiseLab from the connected apps in their Etsy account. Delete `tokens.json`.
- **Etsy app keys leaked:** email security@etsy.com immediately and ask for new ones.
- **AI key leaked:** delete it on the AI company's website.
- **Website password leaked:** set a new one. This logs everyone off.

## 2. Write down what you know
- When it happened, when you found out, and how
- Whose information it is, and what kind (listings, shop details, access tokens, email addresses)
- What you've done so far

Don't delete logs or files: they show what happened.

## 3. Tell people

| Who | When | How |
|---|---|---|
| Etsy | Within 24 hours of finding out, if information from Etsy is or may be affected | dpo@etsy.com |
| The sellers affected | Within 24 hours of finding out, if their Etsy information is or may be affected | Email |
| The UK regulator (ICO) | Within 72 hours of finding out, unless it's unlikely to put anyone at risk | ico.org.uk, "Report a breach" |

Don't wait until you know everything. Send what you have, then follow up.

### Message to Etsy
> Subject: Data breach notice: BatchwiseLab
>
> I run BatchwiseLab, which uses the Etsy API. On [date and time, with time zone] I found out about a [confirmed / suspected] breach involving Etsy member data.
>
> What happened: [short description]
> Information affected: [what kind, and how many shops]
> What I've done: [steps taken]
>
> I'll send an update by [date and time]. You can reach me at [email or phone].

### Message to a seller
> Subject: Important: your information in BatchwiseLab
>
> On [date] I found out that [what happened]. This [has / may have] affected [what information].
>
> I've [steps taken]. Please [what they should do, such as removing BatchwiseLab from their Etsy account's connected apps].
>
> I'm sorry this happened. I've told Etsy, and I'll write again by [date]. Reply here with any questions.

## 4. Afterwards
- Find the cause and fix it before turning the website back on.
- Keep a record of what happened and what you decided, even if you didn't need to report it.
