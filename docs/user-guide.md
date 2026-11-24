# User guide

## For doctors

### Getting started

1. Open the app and enter your email. You will get a 6-digit code; type it in. There is no password.
2. Answer the five short setup steps: about you, your practice, your content preferences, your brand colours
   and logo, and (optionally) examples of your past posts. You can change all of it later under **Profile** and **Brand**.
3. Your first month is a free trial. The banner at the top shows when it ends.

Do not upload anything that identifies a patient.

### Topics and the calendar

- **Topics → Add your own topic.** If something very similar already exists you will be told; you can add it anyway.
- **Suggest 5 topics with AI** gives ideas based on your specialty and what you have already covered.
  Accept the ones you like, reject the rest. New ideas also arrive each morning unless you pause them in **Profile**.
- **Calendar → Plan this month with AI** fills your free posting days, following the posts-per-week setting
  in your profile. Move or remove anything.
- Topics on the calendar are turned into posts automatically one day before their date.
  To start one now, press **Create post** on a planned topic.

### Reviewing a post

A post takes two to three minutes to prepare. You will be notified in the app and by email. Open it under **Posts**.

1. **Check before approving** lists anything that needs your eye: doses, urgent-care advice, age thresholds,
   points where the sources disagree.
2. Look at the image(s) and caption. Use the language tabs if your post is in more than one language.
3. **Research and sources** shows every claim with the exact sentence it came from and a link to the page.
   "Verified" means we found that sentence on the page. "Not used" claims were left out of your post.
4. Then choose:
   - **Approve this version**, or
   - **Ask for changes in your own words**: for example "make it simpler for parents", "use Urdu",
     "change the image", "make it shorter". A new version arrives in about a minute, or
   - **Edit caption** yourself, or
   - **Reject**.

Nothing is ever published without your approval. If you change a post after approving it, it needs your
approval again. **Version history** shows every version and what you asked for.

### Publishing

- **Accounts → Connect with Facebook.** You sign in on Facebook and choose your Page. We never see your
  password. You need a Facebook Page (not a personal profile). For Instagram, switch to a professional account
  and link it to that Page; it then connects in the same step.
- On an approved post, tick the accounts, optionally pick a date and time, and press **Publish now** or **Schedule**.
- **WhatsApp:** open the approved post on your phone and tap **Share to WhatsApp**, then choose your group.
  WhatsApp does not allow apps to post into your groups automatically.
- **Unpublish** takes a post down from Facebook and cancels anything scheduled. Instagram posts have to be
  deleted in the Instagram app.
- If an account shows "needs reconnecting", press **Connect with Facebook** again.

### Subscription

**Subscription** shows your plan, how many posts you have used this month, and the plans on offer. Choosing a
plan creates an invoice with our bank details and a payment reference. Transfer the amount with that reference;
your plan starts when we confirm the payment. You can print the invoice or save it as a PDF.

### Analytics

**Analytics** shows how many posts you have created and published and how quickly you review drafts.
Likes and reach from Facebook and Instagram are not shown yet.

---

## For the platform admin

Sign in with an email listed in `PLATFORM_ADMIN_EMAILS`. You land on the admin dashboard.

- **Overview:** doctors, subscriptions, monthly recurring revenue, posts, problems, AI usage with estimated
  cost, and system health.
- **Tenants:** search and filter accounts, see their users, posts and estimated AI cost, suspend or re-activate.
  Suspending signs the tenant's users out immediately.
- **Plans:** set the name, prices, trial length and limits of each plan, and switch plans on or off. Doctors
  only see plans that are on and have a price. Limit changes apply to current subscribers at once.
  Limits: `posts_per_month`, `social_accounts` (accounts per post), `formats`, `languages`,
  `revisions_per_post`, `ai_topic_requests_per_day`.
- **Invoices:** when a bank transfer arrives, find the invoice by its reference and press **Record payment**.
  That activates the plan. Cancel invoices that will not be paid.
- **Issues:** posts that failed, publishing that failed, and high-severity safety flags. Check this daily.

### Daily routine

1. **Invoices:** match bank transfers to invoices and record them.
2. **Issues:** follow up failed posts and publishing with the doctor if they have not retried.
3. **Overview:** glance at system health and the AI cost estimate.
