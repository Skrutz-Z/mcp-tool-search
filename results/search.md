# Search quality

60 requests, 120 tools. The raw request is the query.

| Right tool is in the first | 1 | 3 | 5 | 10 |
|---|---|---|---|---|
| direct requests | 100% | 100% | 100% | 100% |
| paraphrase requests | 13% | 27% | 27% | 53% |

Not in the first 5 (22):

- There is a typo on the acme/web pricing page. File a bug so someone fixes it (`github.create_issue`)
- Ship PR 17 in acme/api into main (`github.merge_pull_request`)
- Did the tests pass on acme/web last night? (`github.list_workflow_runs`)
- Get Priya and Tom to look over PR 31 in acme/web (`github.request_review`)
- Let the sales channel know the demo is at 3 (`slack.send_message`)
- Give the last post in general a thumbs up (`slack.add_reaction`)
- I'm away next week. Block it off and turn down anything that comes in (`calendar.set_out_of_office`)
- I can't make meeting E-5. Tell them no (`calendar.respond_to_invite`)
- Push my 2pm E-9 back an hour (`calendar.update_event`)
- I want customers to pick a time with me themselves (`calendar.create_booking_link`)
- Newsletters should skip my inbox from now on (`email.create_filter`)
- Get the PDF that came with e-18 (`email.download_attachment`)
- We met a new prospect called Globex. Put them in the system (`crm.create_account`)
- What have we talked about with account A-2 so far? (`crm.list_activities`)
- Lena is taking over account A-7 from me (`crm.assign_owner`)
- Move S-8 from basic to pro (`billing.change_plan`)
- Tell the customer on T-4 that their parcel shipped (`support.reply_to_ticket`)
- Are customers happier than last month? (`support.get_satisfaction_scores`)
- Sam left the project and should not be able to open F-3 any more (`drive.remove_access`)
- We need to hire another backend engineer (`hr.open_position`)
- The release of search broke production. Undo it (`infra.rollback_service`)
- The site is down and customers are complaining. Wake someone up (`infra.create_incident`)

Time per search: 0.17 ms.
