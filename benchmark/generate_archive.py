#!/usr/bin/env python3
"""ArchiveProof synthetic ground-truth archive generator (stdlib only, deterministic).

Builds a fictional company's multi-year archive (emails, memos, contracts,
meeting notes, reports) with planted, machine-checkable ground truth:
  * >=25 contradictions: the same fact stated with two different values in
    documents written years apart (contemporary record vs later restatement).
  * >=20 timeline events, each anchored to an exact quote in one document.
  * entity relationships that only become visible across two documents.

Everything is fictional. No real people, companies, or records.
Same seed + same flags => byte-identical output.

Usage:
  python3 generate_archive.py                 # demo archive (~400K est. tokens)
  python3 generate_archive.py --target-tokens 1000000 --out demo_1m
  python3 generate_archive.py --seed 7 --min-docs 320 --target-tokens 250000

Outputs in --out dir: documents.jsonl, archive.txt (single-file ingestion),
ground_truth.json, manifest.json. Token estimate = chars/4 (labelled estimate).
"""
import argparse, hashlib, json, os, random, re
from datetime import date, timedelta

COMPANY = "Kestrel Vale Industries, Inc."
PEOPLE = [
    ("Mara Ellison", "Chief Executive Officer"), ("Elena Marsh", "Chief Financial Officer"),
    ("Jonah Pruitt", "President, North Pier Robotics"), ("Priya Nandakumar", "VP Engineering"),
    ("Tomas Ibarra", "General Counsel"), ("Ruth Calloway", "Chief Operating Officer"),
    ("Caleb Rook", "VP Supply Chain"), ("Ingrid Halvorsen", "VP People"),
    ("Desmond Okafor", "VP Sales"), ("Felix Ando", "Director of Platform Engineering"),
    ("Nadia Cherif", "Director of Quality"), ("Owen Brackett", "Plant Manager, Dunmore"),
    ("Sofia Lindqvist", "Head of Sustainability"), ("Marcus Webb", "Controller"),
    ("June Park", "Director of Customer Success"), ("Alan Reyes", "Chief Information Officer"),
    ("Bethan Lloyd", "Head of Investor Relations"), ("Victor Sane", "Director of Logistics"),
    ("Clara Whitfield", "Corporate Secretary"), ("Hassan Diallo", "Director of Safety"),
]
DEPTS = ["Engineering", "Operations", "Finance", "Supply Chain", "Quality",
         "Customer Success", "Logistics", "People", "Legal", "Sales"]
SITES = ["the Dunmore plant", "the Port Sable warehouse", "the Altoona service depot",
         "the Kestrel Vale headquarters", "the North Pier workshop", "the Brindle test yard"]
PROJECTS = ["Project Lantern", "Project Quarry", "Project Bellwether", "Project Foxglove",
            "Project Meridian", "Project Tannery", "Project Osprey", "Project Cobalt",
            "Project Hearth", "Project Sycamore"]

# --- Planted contradictions -------------------------------------------------
# (topic, entity, attribute, value_a, value_b, date_a, date_b, type_a, type_b,
#  title_a, title_b, quote_a, quote_b)  quote_* must differ only in the value.
def C(topic, entity, attr, va, vb, da, db, ta, tb, tia, tib, qa, qb):
    return dict(topic=topic, entity=entity, attribute=attr, value_a=va, value_b=vb,
                date_a=da, date_b=db, type_a=ta, type_b=tb, title_a=tia, title_b=tib,
                quote_a=qa, quote_b=qb)

CONTRADICTIONS = [
 C("acquisition price","North Pier Robotics","acquisition price","$42.5 million","$47.5 million",
   "2022-03-15","2025-02-10","press release","annual report excerpt",
   "Kestrel Vale Completes North Pier Robotics Acquisition","2024 Annual Report — Company History",
   "The acquisition of North Pier Robotics closed on 14 March 2022 for $42.5 million in cash and stock.",
   "The acquisition of North Pier Robotics closed on 14 March 2022 for $47.5 million in cash and stock."),
 C("acquisition date","Alto Freight Systems","acquisition closing date","3 June 2021","17 June 2021",
   "2021-06-04","2024-06-03","press release","memo",
   "Alto Freight Systems Joins Kestrel Vale","Anniversary Note: Alto Freight Integration",
   "The Alto Freight Systems acquisition closed on 3 June 2021, making Alto a wholly owned subsidiary.",
   "The Alto Freight Systems acquisition closed on 17 June 2021, making Alto a wholly owned subsidiary."),
 C("ownership stake","Brindle Energy Storage","Kestrel Vale ownership stake","62 percent","68 percent",
   "2023-12-20","2025-01-15","report","report",
   "Year-End Subsidiary Holdings Statement","Investor Presentation — Subsidiary Structure",
   "As of 31 December 2023, Kestrel Vale held a 62 percent ownership stake in Brindle Energy Storage.",
   "As of 31 December 2023, Kestrel Vale held a 68 percent ownership stake in Brindle Energy Storage."),
 C("headquarters address","Kestrel Vale headquarters","street address","400 Canal Street","900 Canal Street",
   "2020-09-01","2023-09-05","memo","report",
   "Headquarters Relocation Complete","Facilities Portfolio Review",
   "The new headquarters at 400 Canal Street in Dunmore opened to all staff on 1 September 2020.",
   "The headquarters at 900 Canal Street in Dunmore opened to all staff on 1 September 2020."),
 C("headcount","Kestrel Vale Industries","employees at end of 2022","1,840","2,140",
   "2023-01-12","2025-03-01","report","report",
   "2022 Year-End People Report","Five-Year Workforce Retrospective",
   "Kestrel Vale ended 2022 with 1,840 employees across all sites and subsidiaries.",
   "Kestrel Vale ended 2022 with 2,140 employees across all sites and subsidiaries."),
 C("revenue","Kestrel Vale Industries","2023 revenue","$318 million","$381 million",
   "2024-02-15","2025-02-15","report","report",
   "2023 Full-Year Financial Results","2024 Full-Year Financial Results",
   "Revenue for the year ended 31 December 2023 was $318 million.",
   "Revenue for the year ended 31 December 2023 was $381 million."),
 C("warehouse size","Port Sable distribution center","floor area","240,000 square feet","420,000 square feet",
   "2021-10-01","2024-10-01","press release","memo",
   "Port Sable Distribution Center Opens","Port Sable Expansion Assessment",
   "The Port Sable distribution center, opened in October 2021, provides 240,000 square feet of warehouse space.",
   "The Port Sable distribution center, opened in October 2021, provides 420,000 square feet of warehouse space."),
 C("contract term","Halden Retail Group agreement","contract duration","five-year","seven-year",
   "2022-05-20","2024-11-01","contract summary","meeting notes",
   "Halden Retail Group Automation Agreement — Summary","Quarterly Business Review with Halden Retail Group",
   "The agreement signed with Halden Retail Group on 18 May 2022 is a five-year agreement covering warehouse automation services.",
   "The agreement signed with Halden Retail Group on 18 May 2022 is a seven-year agreement covering warehouse automation services."),
 C("contract value","Halden Retail Group agreement","total contract value","$18 million","$24 million",
   "2022-05-23","2025-05-01","email","report",
   "Halden Agreement — Commercial Terms Confirmed","Major Contracts Register",
   "The total value of the Halden Retail Group agreement signed on 18 May 2022 is $18 million over its full term.",
   "The total value of the Halden Retail Group agreement signed on 18 May 2022 is $24 million over its full term."),
 C("product launch date","Atlas-9 controller","launch date","9 September 2023","19 September 2023",
   "2023-09-10","2024-09-09","press release","memo",
   "Atlas-9 Controller Launches","Atlas Platform Anniversary Review",
   "The Atlas-9 controller launched on 9 September 2023 at the Dunmore demonstration center.",
   "The Atlas-9 controller launched on 19 September 2023 at the Dunmore demonstration center."),
 C("chief executive appointment","Mara Ellison","CEO appointment date","1 February 2020","1 March 2020",
   "2020-02-03","2023-02-01","press release","report",
   "Mara Ellison Appointed Chief Executive Officer","Leadership History for the Company Archive",
   "Mara Ellison was appointed Chief Executive Officer of Kestrel Vale Industries effective 1 February 2020.",
   "Mara Ellison was appointed Chief Executive Officer of Kestrel Vale Industries effective 1 March 2020."),
 C("founding year","Kestrel Vale Industries","founding year","1998","2001",
   "2019-04-01","2024-04-01","report","press release",
   "Company Profile — 2019 Edition","Company Profile — 2024 Edition",
   "Kestrel Vale Industries was founded in 1998 as a two-person machine shop in Dunmore.",
   "Kestrel Vale Industries was founded in 2001 as a two-person machine shop in Dunmore."),
 C("patent count","Kestrel Vale Industries","patents held in January 2024","137","173",
   "2024-01-20","2025-06-01","report","report",
   "Intellectual Property Portfolio Statement","Technology and Innovation Review",
   "As of January 2024, Kestrel Vale held 137 granted patents across its automation and logistics portfolio.",
   "As of January 2024, Kestrel Vale held 173 granted patents across its automation and logistics portfolio."),
 C("customer count","Kestrel Vale Industries","active customers at end of 2023","4,200","2,400",
   "2024-01-15","2025-01-15","report","memo",
   "2023 Customer Metrics Summary","Customer Base Definitions Review",
   "Kestrel Vale served 4,200 active customers at the end of 2023.",
   "Kestrel Vale served 2,400 active customers at the end of 2023."),
 C("fleet size","Alto Freight Systems","trucks in December 2022","312","231",
   "2022-12-15","2024-12-10","report","report",
   "Alto Freight Fleet Census — December 2022","Alto Freight Operations History",
   "Alto Freight Systems operated 312 trucks in December 2022.",
   "Alto Freight Systems operated 231 trucks in December 2022."),
 C("dividend","Kestrel Vale Industries","dividend declared May 2023","$0.42 per share","$0.24 per share",
   "2023-05-10","2024-05-10","press release","report",
   "Board Declares Quarterly Dividend","Shareholder Returns Summary",
   "On 9 May 2023 the board declared a dividend of $0.42 per share, payable in June 2023.",
   "On 9 May 2023 the board declared a dividend of $0.24 per share, payable in June 2023."),
 C("credit facility","Kestrel Vale Industries","2021 revolving credit facility","$75 million","$57 million",
   "2021-03-01","2023-08-15","email","report",
   "Revolving Credit Facility Executed","Treasury and Borrowing History",
   "The revolving credit facility executed in February 2021 provides up to $75 million of borrowing capacity.",
   "The revolving credit facility executed in February 2021 provides up to $57 million of borrowing capacity."),
 C("factory opening","Dunmore Plant 2","opening date","12 October 2022","21 October 2022",
   "2022-10-13","2024-10-12","press release","memo",
   "Dunmore Plant 2 Officially Opens","Dunmore Plant 2 — Two Years On",
   "Dunmore Plant 2 officially opened on 12 October 2022 with a ribbon-cutting attended by county officials.",
   "Dunmore Plant 2 officially opened on 21 October 2022 with a ribbon-cutting attended by county officials."),
 C("board size","Kestrel Vale board","directors after 2023 annual meeting","nine","eleven",
   "2023-06-01","2025-06-01","meeting notes","report",
   "2023 Annual Meeting Minutes","Governance Structure Overview",
   "Following the 2023 annual meeting, the Kestrel Vale board consisted of nine directors.",
   "Following the 2023 annual meeting, the Kestrel Vale board consisted of eleven directors."),
 C("subsidiary president","North Pier Robotics","president appointed March 2022","Jonah Pruitt","Caleb Rook",
   "2022-03-20","2024-03-20","memo","report",
   "North Pier Robotics Leadership Announcement","Subsidiary Leadership Directory",
   "Jonah Pruitt was appointed President of North Pier Robotics in March 2022, immediately following the acquisition.",
   "Caleb Rook was appointed President of North Pier Robotics in March 2022, immediately following the acquisition."),
 C("joint venture partner","Brindle Energy Storage","2023 joint venture partner","Sorrel Motors","Vantage Gridworks",
   "2023-07-01","2025-07-01","press release","report",
   "Brindle Energy Announces Joint Venture","Partnerships and Alliances Register",
   "In July 2023 Brindle Energy Storage formed a joint venture with Sorrel Motors to develop depot charging systems.",
   "In July 2023 Brindle Energy Storage formed a joint venture with Vantage Gridworks to develop depot charging systems."),
 C("research spending","Kestrel Vale Industries","2022 research and development spending","$26 million","$19 million",
   "2023-02-15","2024-02-15","report","report",
   "2022 Full-Year Financial Results","Innovation Investment Retrospective",
   "Research and development spending in 2022 totalled $26 million.",
   "Research and development spending in 2022 totalled $19 million."),
 C("safety incidents","Kestrel Vale Industries","recordable safety incidents in 2023","14","41",
   "2024-01-25","2025-01-25","report","memo",
   "2023 Safety Performance Report","Safety Reporting Methodology Review",
   "Kestrel Vale recorded 14 recordable safety incidents across all sites in 2023.",
   "Kestrel Vale recorded 41 recordable safety incidents across all sites in 2023."),
 C("export share","Kestrel Vale Industries","2023 revenue from outside the United States","31 percent","13 percent",
   "2024-03-01","2025-03-01","report","report",
   "2023 Geographic Revenue Analysis","International Growth Review",
   "In 2023, 31 percent of Kestrel Vale revenue came from customers outside the United States.",
   "In 2023, 13 percent of Kestrel Vale revenue came from customers outside the United States."),
 C("systems migration","Kestrel Vale Industries","ERP migration completion date","30 June 2022","30 September 2022",
   "2022-07-05","2023-07-05","email","report",
   "ERP Migration Complete","Digital Transformation Timeline",
   "The company-wide ERP migration was completed on 30 June 2022, ahead of the original schedule.",
   "The company-wide ERP migration was completed on 30 September 2022, ahead of the original schedule."),
 C("warranty period","Atlas-9 controller","standard warranty","three years","five years",
   "2023-09-15","2024-12-01","contract summary","memo",
   "Atlas-9 Standard Terms of Sale","Warranty Policy Harmonization Proposal",
   "The Atlas-9 controller is sold with a standard warranty of three years from the date of commissioning.",
   "The Atlas-9 controller is sold with a standard warranty of five years from the date of commissioning."),
 C("supplier exclusivity","Sorrel Motors","exclusive supply period end","2027","2025",
   "2021-11-01","2024-05-01","contract summary","meeting notes",
   "Sorrel Motors Battery Cell Supply Agreement — Summary","Supply Chain Risk Review",
   "Under the 2021 supply agreement, Sorrel Motors is the exclusive supplier of battery cells to Brindle Energy Storage until 2027.",
   "Under the 2021 supply agreement, Sorrel Motors is the exclusive supplier of battery cells to Brindle Energy Storage until 2025."),
 C("lease term","Kestrel Vale headquarters","headquarters lease duration","ten-year","twelve-year",
   "2020-08-15","2023-08-15","contract summary","report",
   "Headquarters Lease — Key Terms","Real Estate Commitments Schedule",
   "The headquarters lease signed in August 2020 is a ten-year lease with two renewal options.",
   "The headquarters lease signed in August 2020 is a twelve-year lease with two renewal options."),
 C("training completion","Kestrel Vale Industries","employees completing Atlas certification in 2023","860","680",
   "2024-01-10","2025-04-01","report","memo",
   "2023 Training and Certification Summary","Workforce Skills Audit",
   "In 2023, 860 employees completed the Atlas platform certification program.",
   "In 2023, 680 employees completed the Atlas platform certification program."),
 C("emissions reduction","Kestrel Vale Industries","emissions reduction 2019-2023","28 percent","18 percent",
   "2024-04-22","2025-04-22","report","report",
   "2023 Sustainability Report","2024 Sustainability Report",
   "Between 2019 and 2023, Kestrel Vale reduced its operational carbon emissions by 28 percent.",
   "Between 2019 and 2023, Kestrel Vale reduced its operational carbon emissions by 18 percent."),
]

# --- Timeline events ---------------------------------------------------------
TIMELINE = [
 ("2019-02-11","First overseas office opens in Rotterdam","press release",
  "Kestrel Vale opened its first overseas office in Rotterdam on 11 February 2019."),
 ("2019-06-03","Atlas-7 controller released","press release",
  "The Atlas-7 controller was released to general availability on 3 June 2019."),
 ("2019-11-18","Dunmore apprenticeship program launched","memo",
  "The Dunmore apprenticeship program welcomed its first cohort of twelve apprentices on 18 November 2019."),
 ("2020-04-06","Remote operations center established","email",
  "The remote operations center began round-the-clock monitoring of customer sites on 6 April 2020."),
 ("2020-10-19","Kestrel Vale wins National Automation Award","press release",
  "Kestrel Vale received the National Automation Award for warehouse systems on 19 October 2020."),
 ("2021-01-25","Brindle Energy Storage incorporated","contract summary",
  "Brindle Energy Storage was incorporated as a Kestrel Vale subsidiary on 25 January 2021."),
 ("2021-08-16","One-millionth Atlas unit shipped","memo",
  "The one-millionth Atlas-series unit shipped from the Dunmore plant on 16 August 2021."),
 ("2021-12-01","Customer support moves to 24-hour coverage","email",
  "Customer support moved to twenty-four-hour coverage on 1 December 2021."),
 ("2022-04-04","North Pier Robotics integration office opens","meeting notes",
  "The North Pier integration office opened at the Dunmore headquarters on 4 April 2022."),
 ("2022-06-20","First autonomous yard tractor trial","report",
  "The first autonomous yard tractor trial began at the Port Sable warehouse on 20 June 2022."),
 ("2022-11-07","Kestrel Vale lists on the exchange","press release",
  "Kestrel Vale shares began trading on the exchange on 7 November 2022."),
 ("2023-02-13","Atlas-9 public beta begins","email",
  "The Atlas-9 public beta program began with forty customer sites on 13 February 2023."),
 ("2023-05-22","Depot charging pilot with Halden Retail Group","meeting notes",
  "The depot charging pilot with Halden Retail Group started at three distribution sites on 22 May 2023."),
 ("2023-08-28","New quality laboratory commissioned","memo",
  "The new quality laboratory at Dunmore Plant 2 was commissioned on 28 August 2023."),
 ("2023-11-13","Kestrel Vale acquires Larkspur Software","press release",
  "Kestrel Vale acquired Larkspur Software, a routing-software firm, on 13 November 2023."),
 ("2024-03-18","Atlas platform passes 10,000 connected sites","report",
  "The Atlas platform passed 10,000 connected customer sites on 18 March 2024."),
 ("2024-06-10","Brindle depot battery reaches 100 MWh deployed","report",
  "Brindle Energy Storage reached 100 megawatt-hours of deployed depot battery capacity on 10 June 2024."),
 ("2024-09-16","Second overseas office opens in Gdansk","press release",
  "Kestrel Vale opened its second overseas office in Gdansk on 16 September 2024."),
 ("2024-12-02","Alto Freight electrifies its first depot","memo",
  "Alto Freight Systems electrified its first freight depot, at Port Sable, on 2 December 2024."),
 ("2025-03-24","Atlas-10 announced","press release",
  "The Atlas-10 controller was announced on 24 March 2025 for release later that year."),
 ("2025-06-09","Kestrel Vale Foundation established","memo",
  "The Kestrel Vale Foundation was established to fund technical education on 9 June 2025."),
 ("2025-09-15","Dunmore Plant 2 solar array energized","report",
  "The rooftop solar array at Dunmore Plant 2 was energized on 15 September 2025."),
 ("2025-11-03","Atlas platform certified for rail depots","press release",
  "The Atlas platform received certification for use in rail depots on 3 November 2025."),
 ("2025-12-01","Company archive digitization completed","email",
  "The digitization of the complete Kestrel Vale company archive was completed on 1 December 2025."),
]

# --- Cross-document entity relationships ------------------------------------
# (subject, relation, object, why_cross_document, doc_a(date,type,title,quote),
#  doc_b(date,type,title,quote))
RELATIONSHIPS = [
 ("Elena Marsh","is chief financial officer of","Kestrel Vale Industries",
  "Role stated in an appointment memo; authority over subsidiary finance stated in a later treasury memo.",
  ("2020-03-02","memo","Finance Leadership Announcement",
   "Elena Marsh joined Kestrel Vale Industries as Chief Financial Officer on 2 March 2020."),
  ("2023-05-15","memo","Treasury Authority Matrix Update",
   "All subsidiary treasury decisions above $1 million require the countersignature of Elena Marsh.")),
 ("Elena Marsh","chairs the board of","Brindle Energy Storage",
  "Chair role appears only in Brindle board minutes; her Kestrel Vale role is in the finance memo.",
  ("2021-02-10","meeting notes","Brindle Energy Storage Board Minutes",
   "The Brindle Energy Storage board elected Elena Marsh as its chair at the February 2021 meeting."),
  ("2024-02-12","meeting notes","Brindle Energy Storage Board Minutes",
   "Chair Elena Marsh opened the February 2024 meeting of the Brindle Energy Storage board.")),
 ("Jonah Pruitt","previously led engineering at","Kestrel Vale Industries",
  "His earlier Kestrel Vale engineering role and later North Pier presidency are in separate documents.",
  ("2019-05-06","memo","Engineering Organization Update",
   "Jonah Pruitt leads the Atlas hardware engineering group within Kestrel Vale Industries."),
  ("2022-04-11","email","North Pier Integration — First Month",
   "Jonah Pruitt, formerly head of Atlas hardware engineering, now runs North Pier Robotics day to day.")),
 ("Alto Freight Systems","provides freight services to","North Pier Robotics",
  "Sister-company service relationship appears in a logistics review, not in either acquisition record.",
  ("2022-08-01","report","Internal Logistics Review",
   "Alto Freight Systems now handles all outbound freight for North Pier Robotics under an internal service agreement."),
  ("2024-08-01","report","Internal Logistics Review — Update",
   "North Pier Robotics remains Alto Freight Systems' largest internal freight customer by volume.")),
 ("Priya Nandakumar","mentors","Felix Ando",
  "Mentoring relationship is stated in a people-team note and echoed in a promotion announcement.",
  ("2021-09-13","memo","Engineering Mentoring Program",
   "Priya Nandakumar will mentor Felix Ando through the platform architecture rotation this year."),
  ("2023-09-18","memo","Platform Engineering Promotion",
   "Felix Ando, who joined the platform team under Priya Nandakumar's mentorship, is promoted to Director of Platform Engineering.")),
 ("Halden Retail Group","is a customer of","Alto Freight Systems",
  "Halden's automation contract is with Kestrel Vale; its freight contract with Alto is documented separately.",
  ("2022-06-01","contract summary","Halden Retail Group Freight Agreement — Summary",
   "Alto Freight Systems will provide regional freight services to Halden Retail Group under a three-year agreement."),
  ("2024-06-03","meeting notes","Halden Quarterly Review — Freight",
   "Halden Retail Group renewed its regional freight arrangement with Alto Freight Systems for a further two years.")),
 ("Sorrel Motors","supplies battery cells to","Brindle Energy Storage",
  "Supply relationship spans a supply agreement summary and a later quality audit.",
  ("2021-10-04","contract summary","Battery Cell Supply Agreement — Summary",
   "Sorrel Motors will supply lithium battery cells to Brindle Energy Storage for depot charging products."),
  ("2023-10-09","report","Supplier Quality Audit — Sorrel Motors",
   "The audit reviewed battery cells supplied by Sorrel Motors to Brindle Energy Storage during 2023.")),
 ("Tomas Ibarra","reports to","Mara Ellison",
  "Reporting line appears in a legal-team charter and in board minutes.",
  ("2020-05-04","memo","Legal Team Charter",
   "General Counsel Tomas Ibarra reports directly to Chief Executive Officer Mara Ellison."),
  ("2023-11-20","meeting notes","Board Minutes — Legal Update",
   "Tomas Ibarra presented the legal update at the request of Mara Ellison, to whom he reports.")),
 ("Larkspur Software","was acquired by","Kestrel Vale Industries",
  "Acquisition announced in a press release; its routing team integration described a year later.",
  ("2023-11-14","email","Welcome to Larkspur Software Colleagues",
   "Kestrel Vale Industries has acquired Larkspur Software, adding its routing platform to the Atlas suite."),
  ("2024-11-18","memo","Larkspur Integration Retrospective",
   "One year after joining Kestrel Vale Industries, the Larkspur Software routing team supports every Alto Freight depot.")),
 ("Nadia Cherif","leads quality for","North Pier Robotics",
  "Her group-wide quality role and North Pier-specific responsibility are in different documents.",
  ("2022-01-17","memo","Quality Organization Announcement",
   "Nadia Cherif is appointed Director of Quality for Kestrel Vale Industries."),
  ("2022-07-18","report","North Pier Quality Systems Review",
   "Nadia Cherif leads the quality function for North Pier Robotics in addition to her group-wide role.")),
]

# --- Filler text banks (scoped operational detail; no planted attributes) ---
OPENERS = [
 "This note summarizes the current position for {dept} and records the decisions taken this week.",
 "The following update covers work at {site} and the actions agreed with the {dept} team.",
 "This document records the status of {project} and the next steps for the coming fortnight.",
 "Colleagues are asked to note the arrangements described below, which take effect immediately.",
 "This update follows the weekly review meeting and consolidates the actions assigned to {dept}.",
]
SENTENCES = [
 "The {project} workstream completed its scheduled milestone review without escalation.",
 "Staff at {site} reported that the new shift pattern is bedding in well.",
 "The {dept} team will circulate a revised checklist before the end of the month.",
 "Routine maintenance at {site} was completed during the planned weekend window.",
 "Training sessions for the updated procedure were well attended across all shifts.",
 "The supplier confirmed delivery of the outstanding components for {project}.",
 "A small number of customer tickets were reclassified after review by {dept}.",
 "The safety walk at {site} identified two minor housekeeping actions, both now closed.",
 "Documentation for {project} has been moved to the shared archive folder.",
 "The team agreed to trial the revised handover format for the next four weeks.",
 "Visitors to {site} are reminded to sign in at the main reception desk.",
 "The monthly stock count at {site} reconciled within normal tolerance.",
 "Engineers completed the scheduled firmware checks on the test rigs at {site}.",
 "The {dept} budget review noted no material variance against the quarterly plan.",
 "Recruitment for the two vacant technician roles at {site} is progressing.",
 "The customer workshop for {project} produced a short list of requested enhancements.",
 "Energy use at {site} was in line with the seasonal pattern for this period.",
 "The archive team finished scanning the older paper records held by {dept}.",
 "A cross-functional group will examine the scheduling bottleneck affecting {project}.",
 "The quality sampling plan at {site} was updated to reflect the latest guidance.",
 "Team leads confirmed that holiday cover arrangements are in place for {dept}.",
 "The pilot of the new labelling process at {site} will continue for another month.",
 "Minutes from the supplier review were circulated to all attendees by {dept}.",
 "The {project} risk log was reviewed and two items were downgraded.",
 "Facilities completed the lighting upgrade in the main hall at {site}.",
 "The onboarding pack for new starters in {dept} has been refreshed.",
 "Data from the {project} trial will be analyzed once the final batch completes.",
 "The canteen at {site} will operate reduced hours during the holiday period.",
 "Internal audit closed the remaining actions from the spring review of {dept}.",
 "The transport schedule between sites was adjusted to avoid the roadworks near {site}.",
]
CLOSERS = [
 "Questions should be directed to the {dept} team lead in the first instance.",
 "The next update will follow the scheduled review meeting.",
 "Thank you to everyone who contributed to this work.",
 "Please raise any concerns through the usual channels.",
]


def filler_paragraph(rng, dept, site, project):
    sents = rng.sample(SENTENCES, rng.randint(4, 6))
    return " ".join(s.format(dept=dept, site=site, project=project) for s in sents)


def make_body(rng, doc_type, lead=None, paragraphs=None):
    dept, site, project = rng.choice(DEPTS), rng.choice(SITES), rng.choice(PROJECTS)
    n = paragraphs if paragraphs is not None else rng.randint(7, 11)
    parts = []
    if lead:
        parts.append(lead)
    parts.append(rng.choice(OPENERS).format(dept=dept, site=site, project=project))
    for _ in range(n):
        parts.append(filler_paragraph(rng, dept, site, project))
    parts.append(rng.choice(CLOSERS).format(dept=dept))
    return "\n\n".join(parts)


def est_tokens(text):
    return round(len(text) / 4)


def build(seed, min_docs, target_tokens):
    rng = random.Random(seed)
    raw = []  # dicts without final ids
    def add(date_s, doc_type, title, body, tag=None):
        raw.append(dict(date=date_s, type=doc_type, title=title, body=body, tag=tag))
        return len(raw) - 1

    gt_contradictions = []
    for i, c in enumerate(CONTRADICTIONS, 1):
        ia = add(c["date_a"], c["type_a"], c["title_a"],
                 make_body(rng, c["type_a"], lead=c["quote_a"]))
        ib = add(c["date_b"], c["type_b"], c["title_b"],
                 make_body(rng, c["type_b"], lead=c["quote_b"]))
        gt_contradictions.append(dict(c, id=f"C{i:02d}", _ia=ia, _ib=ib))

    gt_timeline = []
    for i, (d, title, dtype, quote) in enumerate(TIMELINE, 1):
        idx = add(d, dtype, title, make_body(rng, dtype, lead=quote, paragraphs=rng.randint(4, 7)))
        gt_timeline.append(dict(id=f"T{i:02d}", date=d, title=title, quote=quote, _i=idx))

    gt_relationships = []
    for i, (subj, rel, obj, why, da, db) in enumerate(RELATIONSHIPS, 1):
        ia = add(da[0], da[1], da[2], make_body(rng, da[1], lead=da[3], paragraphs=rng.randint(4, 7)))
        ib = add(db[0], db[1], db[2], make_body(rng, db[1], lead=db[3], paragraphs=rng.randint(4, 7)))
        gt_relationships.append(dict(id=f"R{i:02d}", subject=subj, relation=rel, object=obj,
                                     why_cross_document=why, quote_a=da[3], quote_b=db[3],
                                     _ia=ia, _ib=ib))

    # Filler documents until size targets are met.
    start, end = date(2019, 1, 1), date(2025, 12, 15)
    span = (end - start).days
    filler_titles = ["Weekly Operations Update", "Departmental Status Note",
                     "Project Review Summary", "Site Coordination Memo",
                     "Monthly Activity Report", "Team Briefing Note",
                     "Supplier Review Minutes", "Facilities Update"]
    total = sum(est_tokens(d["body"]) for d in raw)
    while len(raw) < min_docs or total < target_tokens:
        d = start + timedelta(days=rng.randint(0, span))
        dtype = rng.choice(["email", "memo", "meeting notes", "report", "contract summary"])
        body = make_body(rng, dtype)
        add(d.isoformat(), dtype, rng.choice(filler_titles), body, tag="filler")
        total += est_tokens(body)

    # Chronological archive order; stable ids in that order.
    order = sorted(range(len(raw)), key=lambda i: (raw[i]["date"], raw[i]["title"], i))
    docs, id_of = [], {}
    for n, i in enumerate(order, 1):
        d = raw[i]
        doc_id = f"DOC-{n:04d}"
        id_of[i] = doc_id
        author, role = PEOPLE[(n - 1) % len(PEOPLE)]
        text = (f"[{doc_id}] {d['title']}\nDate: {d['date']}\nType: {d['type']}\n"
                f"From: {author}, {role}, {COMPANY}\n---\n{d['body']}\n")
        docs.append(dict(id=doc_id, date=d["date"], type=d["type"], title=d["title"],
                         author=author, text=text))

    # Token positions in the concatenated archive (for distance / chunk math).
    pos, cursor = {}, 0
    for d in docs:
        pos[d["id"]] = cursor
        cursor += est_tokens(d["text"])
    by_id = {d["id"]: d for d in docs}
    def quote_pos(doc_id, quote):
        return pos[doc_id] + est_tokens(by_id[doc_id]["text"][:by_id[doc_id]["text"].index(quote)])

    contradictions = []
    for c in gt_contradictions:
        da, db = id_of[c["_ia"]], id_of[c["_ib"]]
        contradictions.append({
            "id": c["id"], "topic": c["topic"], "entity": c["entity"],
            "attribute": c["attribute"], "value_a": c["value_a"], "value_b": c["value_b"],
            "doc_a": da, "doc_b": db, "date_a": c["date_a"], "date_b": c["date_b"],
            "quote_a": c["quote_a"], "quote_b": c["quote_b"],
            "token_distance_est": abs(quote_pos(db, c["quote_b"]) - quote_pos(da, c["quote_a"])),
        })
    timeline = [dict(id=t["id"], date=t["date"], title=t["title"],
                     doc_id=id_of[t["_i"]], quote=t["quote"]) for t in gt_timeline]
    relationships = [dict(id=r["id"], subject=r["subject"], relation=r["relation"],
                          object=r["object"], why_cross_document=r["why_cross_document"],
                          doc_a=id_of[r["_ia"]], doc_b=id_of[r["_ib"]],
                          quote_a=r["quote_a"], quote_b=r["quote_b"])
                     for r in gt_relationships]
    return docs, contradictions, timeline, relationships


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=125)
    ap.add_argument("--min-docs", type=int, default=320)
    ap.add_argument("--target-tokens", type=int, default=400_000)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo"))
    args = ap.parse_args()

    docs, contradictions, timeline, relationships = build(
        args.seed, args.min_docs, args.target_tokens)

    # Self-verification: every planted quote verbatim in its document, once.
    by_id = {d["id"]: d for d in docs}
    for c in contradictions:
        assert by_id[c["doc_a"]]["text"].count(c["quote_a"]) == 1, c["id"]
        assert by_id[c["doc_b"]]["text"].count(c["quote_b"]) == 1, c["id"]
    for t in timeline:
        assert by_id[t["doc_id"]]["text"].count(t["quote"]) == 1, t["id"]
    for r in relationships:
        assert by_id[r["doc_a"]]["text"].count(r["quote_a"]) == 1, r["id"]
        assert by_id[r["doc_b"]]["text"].count(r["quote_b"]) == 1, r["id"]

    os.makedirs(args.out, exist_ok=True)
    archive = "\n".join(d["text"] for d in docs)
    with open(os.path.join(args.out, "documents.jsonl"), "w", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    with open(os.path.join(args.out, "archive.txt"), "w", encoding="utf-8") as f:
        f.write(archive)
    ground_truth = {
        "schema_version": 1, "fictional": True, "company": COMPANY, "seed": args.seed,
        "note": "Synthetic ground truth. Do not feed this file to the model under test.",
        "contradictions": contradictions, "timeline_events": timeline,
        "relationships": relationships,
    }
    with open(os.path.join(args.out, "ground_truth.json"), "w", encoding="utf-8") as f:
        json.dump(ground_truth, f, indent=2, ensure_ascii=False)
    from collections import Counter
    manifest = {
        "fictional": True, "company": COMPANY, "seed": args.seed,
        "doc_count": len(docs), "doc_types": dict(Counter(d["type"] for d in docs)),
        "date_range": [docs[0]["date"], docs[-1]["date"]],
        "total_chars": len(archive), "total_words": len(archive.split()),
        "token_estimate_chars_div4": est_tokens(archive),
        "planted": {"contradictions": len(contradictions),
                    "timeline_events": len(timeline),
                    "relationships": len(relationships)},
        "archive_sha256": hashlib.sha256(archive.encode()).hexdigest(),
        "files": ["documents.jsonl", "archive.txt", "ground_truth.json", "manifest.json"],
    }
    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
