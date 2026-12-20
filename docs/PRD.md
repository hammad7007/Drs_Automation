# Prolume product requirements document

Dec 20, 2026

## Summary

Prolume (first built as DocContent AI) is a subscription web app that prepares source-checked health education posts for doctors and publishes them to social media after the doctor approves each one.

The doctor sets up a profile and brand once. From then on the app proposes topics, researches each topic on trusted medical sites, writes the post in English and Urdu, designs the images, and waits for the doctor’s decision. Approved posts go to Facebook and Instagram, and can be shared to WhatsApp in two taps.

The first market is Pakistan, starting with paediatricians. Six build phases are complete and the app runs as a Docker stack on a single server. It has not yet been launched to paying doctors; the launch gates are listed under Risks, known gaps and open questions.

## Problem and opportunity

Doctors in Pakistan are expected to keep an active Facebook, Instagram and WhatsApp presence, but few have the time to write, design and schedule posts. The options today are to post nothing, to pay an agency that has no medical training, or to use a general AI tool that invents facts and references.

The risk is specific to medicine. A wrong dose or a made-up guideline published under a doctor’s name can harm a patient and expose the doctor to their regulator.

Prolume’s position is that every medical claim in a post is traced to a sentence the system itself found on a trusted medical site, and that nothing is published until the doctor approves that exact version. Urdu, set in proper Nastaliq type, is supported from the start because most patient audiences read it.

## Goals and non-goals

Goals:

- A doctor with no technical skill can go from sign-up to a first approved post in one sitting.
- Every factual claim in a post links to a source page and the exact sentence it came from.
- No post is ever published without the doctor’s approval of that exact version.
- A post is ready for review within about three minutes of starting.
- Each paid plan earns more than its AI cost, measured per account from real usage.
- One operator can run the platform: plans, payments, problem posts and AI cost are all in one admin dashboard.

Non-goals for this release:

- Diagnosis, treatment advice for an individual, or answers to patient questions.
- Storing or processing any patient data.
- Automatic approval or publishing without a human decision.
- Rendered video or reels.
- Online card payments.
- LinkedIn and website publishing.
- Clinic accounts with several doctors and custom approval chains. The data model allows it; the screens are not built.
- Likes, reach and other engagement figures from the social platforms.

## Users and roles

Each billing account is a tenant. A solo doctor is a tenant with one doctor profile.

| Role | Who | Can do | Cannot do |
| --- | --- | --- | --- |
| Owner | The doctor who signed up | Everything in their account, including choosing a plan | See any other account |
| Doctor | A practising doctor in the account | Create, review, approve and publish posts | See any other account |
| Staff | An assistant or clinic manager | Prepare topics, edit captions, schedule approved posts | Approve content |
| Platform admin | The Prolume operator | Manage accounts, plans, invoices and payments; review failed posts and safety flags; see AI cost | Approve a post; approval belongs to the doctor |

Platform admins have three levels: super admin, admin and support. The super admin signs in with a username and password; everyone else signs in without a password.

## Core user journeys

First-time setup:

1. The doctor signs in with an email code, a mobile number code or Google. There is no password to remember.
2. A five-step wizard collects the profile, practice, content preferences, brand colours and logo, and optional examples of past posts.
3. The first sign-in creates the account on the free trial. The doctor verifies a mobile number before the first trial post is generated.
4. The home screen shows a getting-started checklist that links to each remaining step.

Planning content:

1. The doctor adds topics by hand, asks the AI for five ideas, or lets the AI fill the free posting days of the month.
2. New ideas arrive each morning unless the doctor pauses them.
3. A topic on the calendar becomes a post automatically one day before its date.

Reviewing and publishing a post follows the lifecycle below. The doctor is notified in the app and by email when a draft is ready, checks the flagged points, the image, the caption and the sources, and then approves, asks for changes in plain words, edits the caption, or rejects.

```mermaid
flowchart LR
  T[Topic chosen] --> R[Research]
  R --> D[Draft and image]
  D --> V[Doctor review]
  R -- fewer than 3 verified claims --> N[Needs attention]
  N -- topic edited --> T
  V -- asks for changes --> C[Changes requested]
  C -- new version --> D
  V -- approves --> A[Approved]
  A -- any later edit --> V
  A --> P[Published]
```

An approval covers one version only: any edit after approval sends the post back to review. A post the doctor rejects stops at review. Publishing happens at once or at a scheduled time, and a failed publish can be retried.

Paying:

1. The doctor picks a plan on the Subscription page and receives an invoice with bank details and a payment reference.
2. The doctor pays by bank transfer.
3. An admin records the payment, which activates the plan. A reminder goes out five days before the paid period ends.

## Functional requirements

Every requirement below is built unless the last column says otherwise.

| Area | The product must | Not built yet |
| --- | --- | --- |
| Sign-in | Sign doctors in with a 6-digit email code, a mobile number code or Google. Keep sessions for 30 days. Limit attempts per email and per IP address. | A second sign-in factor for admins |
| Onboarding | Collect profile, audience, languages, tone, posting frequency, platforms, topics to avoid and disclaimer in a five-step wizard. |  |
| Brand | Store colours, fonts, logo and doctor photo, and apply them to every image. Accept uploads up to 10 MB, with the file type checked from its content. | Reading uploaded documents as AI input; malware scanning |
| Topics and calendar | Accept manual topics with a near-duplicate warning. Suggest topics on request and each morning. Fill free posting days for the month, one topic per day. |  |
| Research | Search only the trusted medical sites. For each claim, fetch the page and keep the claim only if its quoted sentence is on the page. Stop the post if fewer than 3 claims are verified. | Trusted-site lists per specialty; reuse of evidence across accounts |
| Writing | Write the post from verified claims only. Translate to Urdu as a separate step. Build references from verified claims, never from the model’s memory. |  |
| Safety review | Flag doses, urgent-care wording, age thresholds and conflicting or unverified sources, and show the flags above the post. | Screening uploads for patient identifiers |
| Design | Generate a text-free illustration, then compose it with exact text, brand colours and logo as a 1080 by 1080 image. Set Urdu in Nastaliq type. | Carousel and text-only formats are switched off; every post is a single image |
| Approval | Let the doctor approve, reject, edit the caption, or ask for changes in plain words. Keep every version. Tie each approval to one version. Block staff from approving. | Approving from an email link without signing in |
| Notifications | Notify in the app and by email when a draft or a change is ready, when a post needs attention or fails, and when new topics arrive. | Notifications by WhatsApp |
| Publishing | Connect a Facebook Page and its Instagram professional account through Facebook’s own login. Publish now or on a schedule. Never post the same version twice. Retry temporary failures after 1, 5 and 15 minutes. Unpublish from Facebook. | LinkedIn and website publishing; Instagram’s AI-content label; deleting Instagram posts, which Instagram’s interface does not allow |
| WhatsApp | Share an approved post through the phone’s share sheet. Send an approved post to a contact, a group or Status from a WhatsApp number the doctor links by QR code, capped at 20 sends an hour. Or send to contacts through Meta’s official WhatsApp interface. |  |
| Subscription | Show the plan, usage and invoices. Enforce plan limits. Stop an expired account from creating or publishing posts. | Online card payment |
| Analytics | Show posts created, posts published and how quickly the doctor reviews drafts. | Likes and reach from the platforms |
| Admin | Show accounts, revenue, plans, invoices, failed posts, high-severity safety flags, system health, and AI tokens and estimated cost by day, step and account. Let the admin suspend an account, edit plans and record payments. | Error tracking and alerting outside the dashboard |

## Plans, pricing and billing

Five plans are defined, priced in Pakistani rupees. An annual payment costs ten months. These are the starting values; an admin can change names, prices and limits at any time, and limit changes apply to current subscribers at once.

| Plan | Price per month (PKR) | Price per year (PKR) | Posts per month | Change requests per post | Accounts per post | AI topic requests per day |
| --- | --- | --- | --- | --- | --- | --- |
| Free trial | 0 |  | 5 in total | 2 | 1 | 5 |
| Starter | 4,900 | 49,000 | 15 | 3 | 2 | 10 |
| Professional | 8,900 | 89,000 | 30 | 5 | 4 | 20 |
| Growth | 15,900 | 159,000 | 60 | 8 | 6 | 40 |
| Clinic and Hospital | 34,900 | 349,000 | 150 | 10 | 12 | 100 |

Every plan includes English and Urdu and the single-image format. The free trial lasts one month, has premium features switched off, and puts a small trial watermark on images.

Billing is by bank transfer. Choosing a plan creates an invoice with bank details and a reference. An admin records the payment, which activates the plan; a renewal extends the paid period. A daily job reminds the owner five days before the end and expires plans that have ended.

The measured AI cost was about 0.30 US dollars per post on two test runs in November 2026, before cost reductions. That figure is the price floor for each plan and needs replacing with a month of real usage.

## Content safety, privacy and abuse protection

Medical governance:

- The doctor is the publisher. An approval belongs to one version, and the publisher checks the approval again immediately before sending.
- Citations are checked, not trusted. Research may use only the trusted sites, and a claim whose quoted sentence is not found on the page never reaches the writer.
- The writer is told to add no medical fact beyond the verified claims. That instruction is not a guarantee, which is why the safety review and the doctor’s approval follow it.
- Safety flags inform the doctor. They do not block approval.
- Content is general health education only, with a disclaimer. The product is not for diagnosis or individual advice.
- Version history and research records cannot be rewritten.

Privacy and security:

- No patient data. Upload screens say not to upload anything that identifies a patient.
- Each account’s data is separated by the database itself, so a missed check in the application cannot expose another account’s data. Tests confirm that a second account receives “not found” for every resource.
- Facebook and Instagram access tokens are encrypted before storage and are never returned or logged.
- Uploaded files are private per account and served through links that expire after 15 minutes.
- Approvals, edits, publishing, sign-ins, plan changes, payments and admin actions are written to a log the application can add to but not change.
- A suspended account’s users are signed out immediately.

Free trial abuse protection:

- One free trial per verified mobile number.
- At most two trial sign-ups from one IP address in 30 days.
- The trial is capped at five posts, and trial images carry a watermark that paid plans remove.

## Technical architecture and deployment

Prolume is one application with clear internal modules, not a set of separate services. At one post per doctor per day the load is small; the hard problems are correctness, approval integrity and the third-party interfaces.

| Part | Technology | Job |
| --- | --- | --- |
| Web app | Next.js | Doctor screens and the admin dashboard |
| API | FastAPI (Python) | Sign-in, roles, account separation and all business rules |
| Worker | Celery with headless Chromium | Runs research, writing, safety review, image composition and publishing in the background |
| Scheduler | Celery beat | Publishes scheduled posts every minute, starts calendar topics hourly, sends daily topic ideas and renewal reminders |
| Database | PostgreSQL with row-level security | All data, separated per account by the database |
| Queue | Redis | Background jobs |
| File storage | Any S3-compatible bucket | Uploads and generated images |
| AI | OpenAI models for research with web search, writing, safety review and illustration | Model per step is a setting, so a step can move to another model or provider |
| Social | Meta Graph interface for Facebook Pages and Instagram | Publishing |
| WhatsApp | Self-hosted WAHA gateway, or Meta’s WhatsApp Cloud interface | Sending approved posts |
| Email and SMS | Any SMTP provider; Twilio for mobile codes | Sign-in codes and notifications |

The whole stack runs from Docker Compose. Three setups exist: local testing, production with its own TLS proxy, and a shared server where another web server already owns ports 80 and 443. On the shared server the worker runs one job at a time, and a stand-in file store and a catch-all mail inbox are in place until a real bucket and SMTP account are configured.

The source code is at [github.com/hammad7007/Drs\_Automation](https://github.com/hammad7007/Drs_Automation).

## Success metrics

No targets have been set yet. The measures below are the ones the product can already report, or should report first; each needs a target before the pilot.

| Measure | Why it matters | Available today |
| --- | --- | --- |
| Posts published per doctor per month | Shows the product is used, not only paid for | Yes, in Analytics and the admin dashboard |
| Time from draft ready to the doctor’s decision | A very short time suggests approving without reading | Yes, in Analytics |
| Share of drafts approved without a change request | Quality of the first draft | Derivable from version history |
| Share of claims verified per post | Health of the research step | Recorded per post |
| Posts stopped for attention or failed | Reliability of research and publishing | Yes, on the admin Issues page |
| AI cost per post and per account | Margin on each plan | Yes, estimated from a price list, not the provider’s invoice |
| Trial accounts that become paid | Whether doctors will pay | Derivable from subscriptions |
| Monthly recurring revenue | Business health | Yes, in the admin dashboard |

Measured so far: a full post took 134 to 171 seconds on test runs, and one run verified 10 of 11 claims.

## Risks, known gaps and open questions

Launch gates, none of which is closed:

- [ ] A clinician reviews the safety rules and a sample of generated posts, including Urdu.
- [ ] A lawyer reviews the terms: the doctor is the publisher and is clinically responsible. This includes local rules on advertising by medical practitioners.
- [ ] Meta Business Verification and App Review are passed. Until then only the Meta app’s own admins and testers can connect a Page. Meta also requires a data-deletion route.
- [ ] Publishing is proven on a real Facebook Page and Instagram account. It has been tested only against a stand-in for Meta.
- [ ] Automated database backups are running and a restore has been tested.
- [ ] Platform admins have a second sign-in factor.
- [ ] Errors raise an alert outside the dashboard.
- [ ] The production server has a public HTTPS address, a real file bucket and a real mail account.

| Risk | Effect | Response |
| --- | --- | --- |
| Incorrect medical content published under a doctor’s name | Patient harm; legal and reputational exposure | Verified claims only, safety flags, required approval, clinician review before launch, unpublish |
| Doctors approve without reading | The approval step protects no one | Flags at the top, sources one tap away, watch time to approve, never offer automatic approval |
| The linked WhatsApp number is banned | The doctor loses that number. Sending through a linked number is not an official WhatsApp interface | Advise a dedicated second number, send only to people who opted in, cap at 20 sends an hour, offer the share sheet and Meta’s official interface instead |
| Meta review is delayed or refused | Facebook and Instagram publishing blocked for real customers | Start early; sharing by hand and through WhatsApp still works |
| AI cost against local prices | Loss on low plans | Limits on posts and change requests per plan, cost measured per account |
| Urdu quality | The core market rejects the output | Native-speaker review; separate translation step; Nastaliq type |
| Expired access tokens | Missed posts | The account is marked as needing reconnection and the doctor is told |
| Source sites block fetching or change | Research fails | The post stops for attention rather than guessing |
| Bank-transfer billing does not scale | Admin time grows with each customer | Add a payment gateway when recording payments takes more than a few hours a month |

Open questions:

- Which clinician and which lawyer will do the pre-launch reviews, and by when?
- What targets apply to each success measure for the pilot?
- Should carousel and text-only formats return, and on which plans?
- Is WhatsApp sending through a linked number acceptable for launch, given the ban risk?
- Who answers support when publishing fails or an account needs reconnecting?
- Which first 5 to 10 doctors will pilot the product?
