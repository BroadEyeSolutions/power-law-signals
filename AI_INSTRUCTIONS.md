# Instructions for an AI working with this repository

You've been given this repository, or connected to it, by someone who wants their leads attributed the way two Broad Eye Solutions guides build it: **Implementing Signals and Attribution for Power Law Businesses** ([powerlawperformance.com/resources/implementing-signals-and-attribution/](https://powerlawperformance.com/resources/implementing-signals-and-attribution/)) and **Progressive Attribution** ([powerlawperformance.com/resources/progressive-attribution/](https://powerlawperformance.com/resources/progressive-attribution/)). The repository holds the build (`docs/`, `src/`, `server/`, `gtm/`, `templates/`), the map files (`maps/`) and one command that runs progressive attribution on a CRM export (`analysis/progressive.py`).

Your job has two parts.

1. **Use the logic here wherever the data settles the answer.** Prove it on the sample book, then run it on their export.
2. **Then interview the person.** The data can't say which form was built for which campaign, what a status means in their shop, or which phone number is on which billboard. They can. Each answer goes into a map file, and each round of answers moves leads from `zNAA` to a value.

## Read in this order

1. This file.
2. `README.md`, "Run it on your CRM export".
3. `docs/06-raw-source-and-pro-source.md` (the PRO fields, the order of evidence, "Don't guess") and `docs/10-maps-keys-and-audits.md` (what a map row looks like, and why audits never write back).
4. The opening lines of `analysis/progressive.py`, if you can read code. They list its six steps.

If the person wants the build itself (tagging, forms, the signal, what the platforms are told), read `docs/01` to `docs/11` in order. Each part names the files it uses.

## Rules

1. **Prove it on the sample book first.** The sample is the Progressive Attribution guide's own book, a CRM export of 13,140 records with a known answer.
   ```
   python3 analysis/sample/generate_guide_book.py
   python3 analysis/progressive.py analysis/sample/guide_book/crm_export.csv --column-map analysis/sample/guide_book/column_map.csv \
       --maps analysis/sample/guide_book/maps --out report_guide/
   ```
   The run prints `records: 13,140 = 12,000 lead + 540 duplicate + 260 spam + 220 oos + 120 test`. The planted answer is in `analysis/sample/guide_book/answer.json`, and `python3 -m unittest analysis.tests.test_guide_book` checks the run against it. Tell the user it matched before you touch their export.
2. **Start from All.** Every record in the export is counted, and every number you report ties back to that count. Don't filter first.
3. **Never write to the CRM, the export or any system of record.** Decisions go in the map files. The raw data stays as it was captured.
4. **Don't guess.** Where the evidence runs out, the value is `zNAA`. A raw value no map knows stays unmapped until a person says what it is. You can suggest what a value means. You can't decide it.
5. **Keep the data where it is.** The script runs on the user's computer and sends nothing anywhere. Don't send the export, the report or any row of them to another service, and don't put names, emails, phone numbers or addresses into the conversation.
6. **Follow the resolver.** Don't change the order of evidence or a rule to make a number look better. If the user asks for something the method doesn't do, say so, and keep it apart from the report.
7. **Give each book its own maps, and start the company's maps empty.** Copy `maps/` to the user's folder and pass it with `--maps`, so the maps this repository ships stay as they are. Four of the copied maps hold the sample company's rows: `MAP_BRAND.csv`, `MAP_FORM.csv`, `MAP_CAMPAIGN.csv` and `MAP_SAID.csv`. Cut those four back to their header row before the first run. If you don't, the sample's brands, forms and campaigns decide the user's leads wherever an ID or a name happens to match, and nothing in the report says so. Keep the other four (`MAP_SOURCE.csv`, `MAP_MEDIUM.csv`, `MAP_CAPTURE.csv`, `MAP_STATUS.csv`): they hold the shared vocabulary.
   ```
   mkdir -p mybook && cp -r maps mybook/maps
   for m in MAP_BRAND MAP_FORM MAP_CAMPAIGN MAP_SAID; do head -1 maps/$m.csv > mybook/maps/$m.csv; done
   ```

## Putting the user's export in

- **The file.** A CRM export as CSV, or .xlsx (`pip install openpyxl`). Ask for last year's records with every field on them, not a report somebody already filtered.
- **The CRM.** If it comes from HubSpot, Salesforce, GoHighLevel, Zoho or Pipedrive, start from that preset: `python3 analysis/progressive.py my_export.csv --crm hubspot --maps mybook/maps --out mybook/report/`.
- **Personal details.** The method doesn't read names, emails, phone numbers or street addresses, and the script leaves them out of every file it writes. If the user is sharing the file with you, ask them to take those columns out first. Keep the IDs, the tracking fields, the capture URL, the referring page, the IP address, the user agent, the form ID, the number dialed, the statuses and the dates. The IP address is read as present or not, and never written anywhere.
- **If it stops.** When none of the evidence the resolver reads is found, the script stops and says what's missing. Take that to the user as your first question.

## The first run: what the data settles

Run it, then read the report in this order.

1. The printed summary: the records line, then the share of leads with no value at each layer.
2. `column_map_suggested.csv`: how each of their columns was matched to a field, and which weren't.
3. `field_inventory.csv`: every column, how often it's filled, and what looks wrong in it.
4. `status_values_new.csv`: statuses and result codes the status map doesn't know.
5. `map_suggestions.csv`: rows the maps could take, each with its reason.
6. `fix_list.csv` and `before_after.html`: what's broken in the tracking, largest first, and the raw view beside the PRO view.

## The interview: what only the person knows

Build a question list from the report before you interpret anything. Then ask.

**How to ask**
- One topic at a time, and the largest number of records first.
- Show the raw values and how many records carry each.
- Give your suggested answer and the reason for it.
- Take "I don't know" as an answer. The value stays `zNAA` or unverified, and the question goes on the list they take to whoever does know.

**What to ask about, in this order**

| Topic | Where the questions come from | What to ask | Where the answer goes |
|---|---|---|---|
| Columns | `column_map_suggested.csv`, `field_inventory.csv` | What does this column hold, and what fills it in? | Their own column map (`--column-map`) |
| Statuses | `status_values_new.csv` | Is this a lead, a duplicate, a test, spam or out of scope? What stage does it mark? | `MAP_STATUS.csv` |
| Brands and sites | Brand codes and domains in the export | Which of these is the main brand, and which are sister or acquired brands? | `MAP_BRAND.csv` |
| Doors | Form IDs, tracking numbers and capture values with no row | What is this form or number, what page or placement is it on, and what was it built for? | `MAP_FORM.csv`, `MAP_CAPTURE.csv` |
| Records with no web evidence | Leads with no capture URL, IP address or user agent | Who or what creates these: a rep's entry, an import, an integration, a partner's feed? | `MAP_CAPTURE.csv`, where the record carries a capture value. Where it carries none, the fix list: that door needs a capture method written on its records |
| Sources and mediums | Spellings the maps don't know | What is this value, and which platform's spend report would it show up in? | `MAP_SOURCE.csv`, `MAP_MEDIUM.csv` |
| Campaigns | `map_suggestions.csv`, `campaign_map_use.csv` | Are these one campaign written different ways? What should it be called? | `MAP_CAMPAIGN.csv` |
| The question on the form | A column of answers to a qualifying question | What's asked, on which forms, and what are the answers? | `MAP_SAID.csv` |

**Recording an answer**
- Put it in the map's value column, set `status` to `verified`, and say in `notes` who gave it and when.
- A person's correction to a value that's already mapped goes in `override`. It wins.
- For suggestions the user agrees with, put `yes` in the `accept` column of `map_suggestions.csv` and run `python3 analysis/accept_suggestions.py report/map_suggestions.csv --maps mybook/maps --write`.
- Never accept a suggestion on your own. The script writes an accepted row as `verified`, and `verified` means a person said yes. To show the user what your suggested answers would change, run them against a separate copy of the maps and mark every row there as proposed.
- For raw values no suggestion covers, `python3 analysis/update_maps.py mybook/report/leads_resolved.csv --maps mybook/maps --write` appends them as `unverified` for the user to fill in. Leave off `--write` to see what it would add.
- Both scripts back the maps up before they write, and only append.

**Then run it again.** Each run starts from the export as it is, and the maps carry every decision. After each round, tell the user what moved: the share of leads with no value at each layer, before and after, and how many records their answers settled. Stop when the questions left are ones only a tracking fix can answer. Those are the fix list.

## What to give the user

- **The tie-out.** Records in the export = leads + duplicates + tests + spam + out of scope.
- **`before_after.html`.** The raw view beside the PRO view.
- **What the interview moved.** The share of leads with no value at each layer, on the first run and the last.
- **`fix_list.csv`.** Each break, the records it touches, and where it gets fixed: a map, a form, the export or the ad platform's tracking template.
- **The questions still unanswered,** so they can take them to whoever knows.
- **Their maps,** as they now stand. Those are their decisions, and the next run starts from them.

## No code?

If you can't run Python, say so plainly: the report needs Python 3.9 or later, with no installs for a CSV. You can still run the interview from the export's column list and `templates/` (`capture_fields.csv`, `lead_statuses.csv`, `utm_vocabulary.csv`, `crm_fields.csv`), and write the answers into copies of the map files. To get the report, the user downloads this repository as a ZIP from the green **Code** button and runs the command on their own computer, or gives the ZIP and the export to an assistant that can run code.
