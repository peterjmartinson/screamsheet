import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock

from screamsheet.factory import ScreamsheetFactory
from screamsheet.briefing import MorningBriefingScreamsheet
from screamsheet.providers.agenda_provider import AgendaProvider
from screamsheet.order import BriefingOrderOptions, ScreamsheetOrder, OutputOrderOptions
from screamsheet.runner import run_order


MOCK_AGENDA_DATA = {
    "date": "2026-08-28",
    "metadata": {"total_events": 1, "total_tasks": 1},
    "agenda": [
        {
            "id": "1",
            "type": "event",
            "title": "Morning Standup",
            "time": "09:00 AM - 09:30 AM",
            "accessory": "Room 101",
        }
    ],
    "sections": [
        {
            "title": "Work",
            "tasks": [
                {
                    "id": "t1",
                    "title": "Review PR",
                    "priority": "high",
                    "assignee": "Peter",
                }
            ],
        }
    ],
}


def test_agenda_provider_mock():
    provider = AgendaProvider(payload={}, api_url="https://fake.url")
    with patch("requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.json.return_value = MOCK_AGENDA_DATA
        mock_resp.raise_for_status.return_value = None
        mock_post.return_value = mock_resp

        day_data = provider.get_day_agenda(datetime(2026, 8, 28))
        assert day_data["date"] == "2026-08-28"
        assert len(day_data["agenda"]) == 1

        multi = provider.get_multi_day_agenda(datetime(2026, 8, 28), num_days=2)
        assert len(multi) == 2


def test_briefing_screamsheet_creation(tmp_path):
    out_pdf = str(tmp_path / "briefing.pdf")
    sheet = ScreamsheetFactory.create_briefing_screamsheet(
        output_filename=out_pdf,
        subscriber_name="Peter",
        payload={},
        include_weather=False,
        date=datetime(2026, 8, 28),
    )
    assert isinstance(sheet, MorningBriefingScreamsheet)
    assert sheet.get_title() == "Peter's Screamsheet"
    assert sheet.get_subtitle() == "Morning Briefing"


def test_briefing_xkcd_toggle(tmp_path):
    out_pdf_with = str(tmp_path / "briefing_with_xkcd.pdf")
    sheet_with = ScreamsheetFactory.create_briefing_screamsheet(
        output_filename=out_pdf_with,
        include_weather=False,
        include_xkcd=True,
        date=datetime(2026, 8, 28),
    )
    sections_with = sheet_with.build_sections()
    assert any(s.title == "XKCD" for s in sections_with)

    out_pdf_without = str(tmp_path / "briefing_no_xkcd.pdf")
    sheet_without = ScreamsheetFactory.create_briefing_screamsheet(
        output_filename=out_pdf_without,
        include_weather=False,
        include_xkcd=False,
        date=datetime(2026, 8, 28),
    )
    sections_without = sheet_without.build_sections()
    assert not any(s.title == "XKCD" for s in sections_without)


def test_briefing_screamsheet_generate(tmp_path):
    out_pdf = str(tmp_path / "test_briefing.pdf")
    sheet = ScreamsheetFactory.create_briefing_screamsheet(
        output_filename=out_pdf,
        payload={},
        include_weather=False,
        include_email_news=False,
        date=datetime(2026, 8, 28),
    )

    with patch.object(AgendaProvider, "get_day_agenda", return_value=MOCK_AGENDA_DATA):
        pdf_path = sheet.generate()
        assert pdf_path == out_pdf


def test_runner_briefing_order(tmp_path):
    order = ScreamsheetOrder(
        output=OutputOrderOptions(directory=str(tmp_path)),
        briefing=BriefingOrderOptions(
            payload={},
            api_url="https://test.url",
            upcoming_days=1,
            include_email_news=False,
        ),
    )
    with patch.object(AgendaProvider, "get_day_agenda", return_value=MOCK_AGENDA_DATA), \
         patch("screamsheet.briefing.morning_briefing.WeatherSection.render", return_value=[]):
        res = run_order(order, today=datetime(2026, 8, 28))
        assert not res.errors
        assert any("BRIEFING" in name for name in res.sheets_generated)


def test_briefing_upcoming_days_modes(tmp_path):
    # Test upcoming_days = 1 (Today + Tomorrow mode)
    sheet_1 = ScreamsheetFactory.create_briefing_screamsheet(
        output_filename=str(tmp_path / "briefing_1.pdf"),
        payload={},
        include_weather=False,
        include_email_news=False,
        upcoming_days=1,
        date=datetime(2026, 8, 28),
    )
    with patch.object(AgendaProvider, "get_day_agenda", return_value=MOCK_AGENDA_DATA):
        pdf_1 = sheet_1.generate()
        assert pdf_1

    # Test upcoming_days = 5 (Next 5 Days mode)
    sheet_5 = ScreamsheetFactory.create_briefing_screamsheet(
        output_filename=str(tmp_path / "briefing_5.pdf"),
        payload={},
        include_weather=False,
        include_email_news=False,
        upcoming_days=5,
        date=datetime(2026, 8, 28),
    )
    with patch.object(AgendaProvider, "get_day_agenda", return_value=MOCK_AGENDA_DATA):
        pdf_5 = sheet_5.generate()
        assert pdf_5


def test_convert_time_to_eastern_and_duration():
    from screamsheet.renderers.agenda import convert_time_to_eastern_and_duration

    # Summer date (EDT is UTC-4): 01:30 PM UTC -> 9:30 AM EDT
    summer_dt = datetime(2026, 9, 1)
    res_summer = convert_time_to_eastern_and_duration("01:30 PM - 02:00 PM", ref_date=summer_dt)
    assert res_summer == "9:30 AM (30 min)"

    # Winter date (EST is UTC-5): 01:30 PM UTC -> 8:30 AM EST
    winter_dt = datetime(2026, 1, 15)
    res_winter = convert_time_to_eastern_and_duration("01:30 PM - 02:00 PM", ref_date=winter_dt)
    assert res_winter == "8:30 AM (30 min)"

    # All day event
    assert convert_time_to_eastern_and_duration("All Day", ref_date=summer_dt) == "All Day"


def test_convert_accessory_to_eastern():
    from screamsheet.renderers.agenda import convert_accessory_to_eastern

    # Summer date (EDT is UTC-4): 06:15 PM UTC -> 2:15 PM EDT
    summer_dt = datetime(2026, 9, 1)
    acc_summer = "Address: 104 Main St, Anytown, USA (15 min drive time. Leave by 06:15 PM)"
    res_summer = convert_accessory_to_eastern(acc_summer, ref_date=summer_dt)
    assert res_summer == "Address: 104 Main St, Anytown, USA (15 min drive time. Leave by 2:15 PM)"

    # Winter date (EST is UTC-5): 06:15 PM UTC -> 1:15 PM EST
    winter_dt = datetime(2026, 1, 15)
    acc_winter = "Address: 104 Main St, Anytown, USA (15 min drive time. Leave by 06:15 PM)"
    res_winter = convert_accessory_to_eastern(acc_winter, ref_date=winter_dt)
    assert res_winter == "Address: 104 Main St, Anytown, USA (15 min drive time. Leave by 1:15 PM)"

    # Morning departure: 01:10 PM UTC -> 9:10 AM EDT
    acc_morning = "Address: 123 Main St (20 min drive time. Leave by 01:10 PM)"
    assert convert_accessory_to_eastern(acc_morning, ref_date=summer_dt) == "Address: 123 Main St (20 min drive time. Leave by 9:10 AM)"

    # Case insensitivity
    assert convert_accessory_to_eastern("leave by 06:15 pm", ref_date=summer_dt) == "leave by 2:15 PM"

    # Non-leave-by accessories preserved
    assert convert_accessory_to_eastern("Room 101", ref_date=summer_dt) == "Room 101"
    assert convert_accessory_to_eastern("Phone: (555) 012-3456", ref_date=summer_dt) == "Phone: (555) 012-3456"
    assert convert_accessory_to_eastern("", ref_date=summer_dt) == ""
    assert convert_accessory_to_eastern(None, ref_date=summer_dt) == ""


def test_agenda_event_leave_by_rendering():
    from screamsheet.renderers.agenda import TwoColumnAgendaSection

    summer_dt = datetime(2026, 9, 1)
    test_data = [
        {
            "date": "2026-09-01",
            "agenda": [
                {
                    "id": "evt-1",
                    "type": "event",
                    "title": "Dentist Appointment",
                    "time": "06:30 PM - 07:30 PM",
                    "accessory": "Address: 104 Main St, Anytown, USA (15 min drive time. Leave by 06:15 PM)",
                }
            ],
            "sections": [],
        }
    ]

    section = TwoColumnAgendaSection(
        date=summer_dt,
        multi_day_data=test_data,
        upcoming_days=1,
    )
    # Check PDF flowables
    events_flowables = section._render_events_block(test_data[0]["agenda"], ref_date=summer_dt)
    rendered_text = " ".join(getattr(f, "text", "") for f in events_flowables)
    assert "2:30 PM (1 hr)" in rendered_text
    assert "Leave by 2:15 PM" in rendered_text
    assert "Leave by 06:15 PM" not in rendered_text

    # Check Markdown
    md = section.render_markdown()
    assert "2:30 PM (1 hr) - Dentist Appointment" in md
    assert "Leave by 2:15 PM" in md
    assert "Leave by 06:15 PM" not in md


def test_sort_agenda_events():
    from screamsheet.renderers.agenda import sort_agenda_events

    ref_date = datetime(2026, 9, 1)
    events = [
        {"title": "Sophia Avery Schwane's birthday", "time": "02:00 AM - 03:00 AM"},  # 10:00 PM EDT
        {"title": "Work stand up", "time": "01:30 PM - 02:00 PM"},                   # 9:30 AM EDT
        {"title": "Buy two LEGO Advent calendars", "time": "01:00 PM - 02:00 PM"},   # 9:00 AM EDT
        {"title": "All Day Event B", "time": "All Day"},                              # Top / 00:00
        {"title": "All Day Event A", "time": "All Day"},                              # Top / 00:00
        {"title": "Apple Store visit", "time": "01:00 PM - 02:00 PM"},               # 9:00 AM EDT (ties with LEGO)
    ]

    sorted_evs = sort_agenda_events(events, ref_date=ref_date)
    titles = [e["title"] for e in sorted_evs]

    assert titles == [
        "All Day Event A",
        "All Day Event B",
        "Apple Store visit",
        "Buy two LEGO Advent calendars",
        "Work stand up",
        "Sophia Avery Schwane's birthday",
    ]


def test_format_due_date():
    from datetime import date as dt_date
    from screamsheet.renderers.agenda import format_due_date

    assert format_due_date("2026-09-15T16:00:00.000Z") == "Sep 15"
    assert format_due_date("2026-09-15T12:00:00Z") == "Sep 15"
    assert format_due_date("2026-09-15") == "Sep 15"
    assert format_due_date(datetime(2026, 9, 15, 12, 0)) == "Sep 15"
    assert format_due_date(dt_date(2026, 9, 15)) == "Sep 15"
    assert format_due_date("") == ""
    assert format_due_date(None) == ""
    assert format_due_date("Not a date") == ""


def test_agenda_task_due_date_formatting():
    from screamsheet.renderers.agenda import TwoColumnAgendaSection

    test_data = [
        {
            "date": "2026-08-28",
            "agenda": [],
            "sections": [
                {
                    "title": "Homework",
                    "tasks": [
                        {
                            "id": "t1",
                            "title": "Math Problem Set",
                            "due": "2026-09-15T16:00:00.000Z",
                            "assignee": "Student",
                        }
                    ],
                }
            ],
        }
    ]

    section = TwoColumnAgendaSection(
        date=datetime(2026, 8, 28),
        multi_day_data=test_data,
        upcoming_days=1,
    )
    # Check PDF flowables
    tasks_flowables = section._render_tasks_block(test_data[0]["sections"])
    rendered_text = " ".join(getattr(f, "text", "") for f in tasks_flowables)
    assert "(Sep 15)" in rendered_text
    assert "Due:" not in rendered_text
    assert "2026-09-15" not in rendered_text

    # Check Markdown
    md = section.render_markdown()
    assert "(Sep 15)" in md
    assert "Due:" not in md
    assert "2026-09-15" not in md


def test_parse_due_date():
    from datetime import date as dt_date
    from screamsheet.renderers.agenda import parse_due_date

    assert parse_due_date("2026-09-18T16:00:00.000Z") == dt_date(2026, 9, 18)
    assert parse_due_date("2026-09-18T12:00:00Z") == dt_date(2026, 9, 18)
    assert parse_due_date("2026-09-18") == dt_date(2026, 9, 18)
    assert parse_due_date(datetime(2026, 9, 18, 8, 30)) == dt_date(2026, 9, 18)
    assert parse_due_date(dt_date(2026, 9, 18)) == dt_date(2026, 9, 18)
    assert parse_due_date(None) is None
    assert parse_due_date("") is None
    assert parse_due_date("invalid-date") is None


def test_classify_and_sort_tasks_by_due():
    from datetime import date as dt_date
    from screamsheet.renderers.agenda import classify_task_due_status, group_and_sort_tasks_by_due

    ref_date = dt_date(2026, 9, 18)
    t_past = {"title": "Overdue Task", "due": "2026-09-10"}
    t_today = {"title": "Today's Task", "due": "2026-09-18"}
    t_future = {"title": "Future Task", "due": "2026-09-25"}
    t_nodue = {"title": "Undated Task", "due": None}

    assert classify_task_due_status(t_past, ref_date) == "past_due"
    assert classify_task_due_status(t_today, ref_date) == "due_today"
    assert classify_task_due_status(t_future, ref_date) == "due_future"
    assert classify_task_due_status(t_nodue, ref_date) == "due_future"

    tasks = [
        {"title": "B-Future", "due": "2026-09-26"},
        {"title": "No-Due-Date", "due": None},
        {"title": "A-Future", "due": "2026-09-20"},
        {"title": "B-Past", "due": "2026-09-15"},
        {"title": "A-Past", "due": "2026-09-10"},
        {"title": "Z-Today", "due": "2026-09-18"},
        {"title": "A-Today", "due": "2026-09-18"},
    ]

    groups = group_and_sort_tasks_by_due(tasks, ref_date)
    cat_keys = [g[0] for g in groups]
    assert cat_keys == ["past_due", "due_today", "due_future"]
    cat_labels = [g[1] for g in groups]
    assert cat_labels == ["PAST", "TODAY", "FUTURE"]

    # past due sorted earliest first
    past_tasks = groups[0][2]
    assert [t["title"] for t in past_tasks] == ["A-Past", "B-Past"]

    # due today sorted by title
    today_tasks = groups[1][2]
    assert [t["title"] for t in today_tasks] == ["A-Today", "Z-Today"]

    # due future sorted earliest date first, then undated at end
    future_tasks = groups[2][2]
    assert [t["title"] for t in future_tasks] == ["A-Future", "B-Future", "No-Due-Date"]


def test_homework_assignee_categorization_rendering():
    from screamsheet.renderers.agenda import TwoColumnAgendaSection

    ref_date = datetime(2026, 9, 18)
    sections_data = [
        {
            "title": "Homework",
            "tasks": [
                # Isaac's tasks
                {"id": "i1", "title": "Math Worksheet", "due": "2026-09-15", "assignee": "Isaac", "labels": ["Math"], "accessory": "PAST DUE"},
                {"id": "i2", "title": "History Reading", "due": "2026-09-18", "assignee": "Isaac", "labels": [{"name": "History"}]},
                {"id": "i3", "title": "Science Fair", "due": "2026-09-22", "assignee": "Isaac", "label": "Science"},
                # Asher's tasks (no past due tasks)
                {"id": "a1", "title": "Spelling List", "due": "2026-09-18", "assignee": "Asher", "labels": ["Spelling"]},
                {"id": "a2", "title": "Book Report", "due": "2026-09-24", "assignee": "Asher", "labels": ["Reading"]},
                {"id": "a3", "title": "Drawing Practice", "due": None, "assignee": "Asher"},
            ],
        }
    ]

    multi_day = [{"date": "2026-09-18", "agenda": [], "sections": sections_data}]
    section = TwoColumnAgendaSection(
        date=ref_date,
        multi_day_data=multi_day,
        upcoming_days=1,
    )

    # 1. Test PDF flowables
    flowables = section._render_tasks_block(sections_data, ref_date=ref_date)
    texts = [getattr(f, "text", "") for f in flowables if hasattr(f, "text")]

    # Check assignee headers
    assert any("Homework &mdash; Isaac" in t for t in texts)
    assert any("Homework &mdash; Asher" in t for t in texts)

    # Under Isaac, all three categories should appear
    isaac_idx = next(i for i, t in enumerate(texts) if "Homework &mdash; Isaac" in t)
    asher_idx = next(i for i, t in enumerate(texts) if "Homework &mdash; Asher" in t)
    assert isaac_idx < asher_idx

    isaac_texts = texts[isaac_idx:asher_idx]
    asher_texts = texts[asher_idx:]

    assert any("PAST" in t for t in isaac_texts)
    assert any("TODAY" in t for t in isaac_texts)
    assert any("FUTURE" in t for t in isaac_texts)

    # Asher has no past due tasks, so PAST should NOT appear under Asher
    assert not any("PAST" in t for t in asher_texts)
    assert any("TODAY" in t for t in asher_texts)
    assert any("FUTURE" in t for t in asher_texts)

    # Check labels and date format: <b>Label</b> Title (Mmm DD)
    all_text = " ".join(texts)
    assert "<b>Math</b> Math Worksheet (Sep 15)" in all_text
    assert "<b>History</b> History Reading (Sep 18)" in all_text
    assert "<b>Science</b> Science Fair (Sep 22)" in all_text
    assert "<b>Spelling</b> Spelling List (Sep 18)" in all_text
    assert "<b>Reading</b> Book Report (Sep 24)" in all_text
    assert "Drawing Practice" in all_text
    # Redundant accessory like (PAST DUE) should be eliminated from the item line
    assert "(PAST DUE)" not in all_text

    # 2. Test Markdown rendering
    md = section.render_markdown()
    assert "### Homework — Isaac" in md
    assert "### Homework — Asher" in md
    assert "#### PAST" in md
    assert "#### TODAY" in md
    assert "#### FUTURE" in md
    assert "**Math** Math Worksheet (Sep 15)" in md
    assert "**History** History Reading (Sep 18)" in md
    assert "**Science** Science Fair (Sep 22)" in md
    assert "**Spelling** Spelling List (Sep 18)" in md
    assert "**Reading** Book Report (Sep 24)" in md
    assert "Drawing Practice" in md
    assert "(PAST DUE)" not in md


def test_matching_section_title_and_assignee_header():
    from screamsheet.renderers.agenda import TwoColumnAgendaSection

    ref_date = datetime(2026, 9, 18)
    sections_matching = [
        {
            "title": "Isaac",
            "tasks": [
                {"id": "i1", "title": "Math Worksheet", "due": "2026-09-15", "assignee": "Isaac", "labels": ["Math"]},
            ],
        },
        {
            "title": "Asher",
            "tasks": [
                {"id": "a1", "title": "Spelling List", "due": "2026-09-18", "assignee": "Asher", "labels": ["Spelling"]},
            ],
        },
    ]

    section = TwoColumnAgendaSection(
        date=ref_date,
        multi_day_data=[{"date": "2026-09-18", "agenda": [], "sections": sections_matching}],
        upcoming_days=1,
    )
    flowables = section._render_tasks_block(sections_matching, ref_date=ref_date)
    texts = [getattr(f, "text", "") for f in flowables if hasattr(f, "text")]

    # Should be simply "Isaac" and "Asher", NOT "Isaac &mdash; Isaac"
    assert "<b>Isaac</b>" in texts
    assert "<b>Asher</b>" in texts
    assert not any("Isaac &mdash; Isaac" in t for t in texts)
    assert not any("Asher &mdash; Asher" in t for t in texts)

    md = section.render_markdown()
    assert "### Isaac\n" in md
    assert "### Asher\n" in md
    assert "Isaac — Isaac" not in md
    assert "Asher — Asher" not in md


def test_agenda_accessory_style_black():
    from reportlab.lib import colors
    from screamsheet.renderers.agenda import TwoColumnAgendaSection

    section = TwoColumnAgendaSection(date=datetime(2026, 9, 18))
    assert section._accessory_style.textColor == colors.black
    assert section._accessory_style.fontName == "Helvetica-Oblique"


def test_gmail_provider_sender_parsing():
    from screamsheet.providers.gmail_provider import _parse_sender

    assert _parse_sender("Not Even Wrong <donotreply@wordpress.com>") == ("Not Even Wrong", "donotreply@wordpress.com")
    assert _parse_sender("Punchbowl News <newsletters@punchbowl.news>") == ("Punchbowl News", "newsletters@punchbowl.news")
    assert _parse_sender("editor@politico.com") == ("Politico", "editor@politico.com")
    assert _parse_sender("") == ("", "")


def test_gmail_provider_fetch_mock():
    import email.message
    from datetime import timezone
    from screamsheet.providers.gmail_provider import GmailNewsProvider

    provider = GmailNewsProvider(username="test@gmail.com", app_password="secret_password", label="Morning Briefing")

    msg = email.message.EmailMessage()
    msg["Subject"] = "Daily Political Briefing"
    msg["From"] = "Punchbowl News <news@punchbowl.news>"
    msg["Date"] = "Fri, 28 Aug 2026 10:00:00 -0400"
    msg.set_content("Congress passes new infrastructure measure today.")

    with patch("imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.select.return_value = ("OK", [b"1"])
        mock_imap.uid.side_effect = [
            ("OK", [b"101"]),
            ("OK", [(b"101 (RFC822 {100})", msg.as_bytes())]),
        ]

        emails = provider.fetch_emails(since=datetime(2026, 8, 28, 12, 0, tzinfo=timezone.utc), lookback_hours=24)
        assert len(emails) == 1
        assert emails[0]["sender"] == "Punchbowl News"
        assert emails[0]["subject"] == "Daily Political Briefing"
        assert "Congress passes new infrastructure" in emails[0]["body"]


def test_email_news_summarizer():
    from screamsheet.llm.summary import EmailNewsSummarizer

    summarizer = EmailNewsSummarizer()
    prompt = summarizer._build_llm_prompt({
        "sender": "Not Even Wrong",
        "subject": "String Theory Update",
        "body": "A new paper tests quantum gravity predictions.",
    })
    assert "Not Even Wrong" in prompt
    assert "String Theory Update" in prompt
    assert "A new paper tests quantum gravity" in prompt


def test_email_news_section_render():
    from screamsheet.renderers.email_news import EmailNewsSection

    mock_provider = MagicMock()
    mock_provider.fetch_emails.return_value = [
        {
            "id": "1",
            "sender": "Not Even Wrong",
            "subject": "Quantum Gravity",
            "date": datetime(2026, 8, 28, 9, 0),
            "body": "Full body text of the article about quantum gravity.",
        }
    ]

    mock_summarizer_cls = MagicMock()
    mock_summarizer_inst = MagicMock()
    mock_summarizer_inst.generate_summary.return_value = (
        "Scientists observed a new quantum resonance. The implications could reshape modern physics in the next decade."
    )
    mock_summarizer_cls.return_value = mock_summarizer_inst

    sec = EmailNewsSection(
        provider=mock_provider,
        date=datetime(2026, 8, 28),
        summarizer_class=mock_summarizer_cls,
    )
    assert sec.page_slot == "back"
    assert sec.has_content() is True

    flowables = sec.render()
    assert len(flowables) > 0
    rendered_text = " ".join(getattr(f, "text", "") for f in flowables)
    assert "Not Even Wrong" in rendered_text
    assert "Quantum Gravity" in rendered_text
    assert "Scientists observed a new quantum resonance" in rendered_text

    md = sec.render_markdown()
    assert "Not Even Wrong" in md
    assert "Scientists observed a new quantum resonance" in md


def test_briefing_two_page_with_email_news(tmp_path):
    import re
    from pathlib import Path

    out_pdf = str(tmp_path / "briefing_two_page.pdf")

    mock_email_provider = MagicMock()
    mock_email_provider.fetch_emails.return_value = [
        {
            "id": "1",
            "sender": "Punchbowl News",
            "subject": "Morning Punch",
            "date": datetime(2026, 8, 28, 7, 30),
            "body": "Big policy developments overnight.",
        }
    ]

    mock_summarizer_inst = MagicMock()
    mock_summarizer_inst.generate_summary.return_value = (
        "Major policy moves were announced in Washington this morning. Key leaders reached a tentative budget compromise."
    )

    sheet = ScreamsheetFactory.create_briefing_screamsheet(
        output_filename=out_pdf,
        subscriber_name="Peter",
        payload={},
        include_weather=False,
        include_email_news=True,
        email_provider=mock_email_provider,
        date=datetime(2026, 8, 28),
    )

    with patch.object(AgendaProvider, "get_day_agenda", return_value=MOCK_AGENDA_DATA), \
         patch("screamsheet.renderers.email_news.EmailNewsSummarizer", return_value=mock_summarizer_inst):
        pdf_path = sheet.generate()
        assert pdf_path == out_pdf
        assert Path(pdf_path).exists()

        # Verify page count is 2 (Page 1: Agenda + XKCD, Page 2: Email news)
        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()
        num_pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf_bytes))
        assert num_pages == 2


def test_matches_important_sender():
    from screamsheet.providers.gmail_provider import _matches_important_sender

    targets = ["annashavin@gmail.com", "mainlineclassical.org"]

    # Exact email match in header
    assert _matches_important_sender("Anna <annashavin@gmail.com>", targets) is True
    assert _matches_important_sender("ANNASHAVIN@GMAIL.COM", targets) is True
    assert _matches_important_sender("annashavin@gmail.com", targets) is True

    # Domain match
    assert _matches_important_sender("Principal <admin@mainlineclassical.org>", targets) is True
    assert _matches_important_sender("<teacher@sub.mainlineclassical.org>", targets) is True

    # Non-match
    assert _matches_important_sender("Stranger <stranger@example.com>", targets) is False
    assert _matches_important_sender("evil@notmainlineclassical.org", targets) is False
    assert _matches_important_sender("someone@gmail.com", targets) is False


def test_important_emails_section_render():
    from screamsheet.renderers.important_emails import ImportantEmailsSection

    mock_provider = MagicMock()
    mock_provider.fetch_important_emails.return_value = [
        {
            "id": "1",
            "sender": "Headmaster <office@mainlineclassical.org>",
            "subject": "School Closure Tomorrow",
            "date": datetime(2026, 8, 28, 8, 0),
            "body": "School will be closed tomorrow due to weather.",
        }
    ]

    mock_summarizer_cls = MagicMock()
    mock_summarizer_inst = MagicMock()
    mock_summarizer_inst.generate_summary.return_value = (
        "School is closed tomorrow due to weather. Check portal for assignments."
    )
    mock_summarizer_cls.return_value = mock_summarizer_inst

    sec = ImportantEmailsSection(
        provider=mock_provider,
        date=datetime(2026, 8, 28),
        senders=["mainlineclassical.org"],
        summarizer_class=mock_summarizer_cls,
    )
    assert sec.page_slot == "back"
    assert sec.has_content() is True

    flowables = sec.render()
    assert len(flowables) > 0
    rendered_text = " ".join(getattr(f, "text", "") for f in flowables)
    assert "Headmaster" in rendered_text
    assert "School Closure Tomorrow" in rendered_text
    assert "School is closed tomorrow" in rendered_text

    md = sec.render_markdown()
    assert "Headmaster" in md
    assert "School Closure Tomorrow" in md
    assert "School is closed tomorrow" in md


def test_briefing_with_important_emails_and_news(tmp_path):
    out_pdf = str(tmp_path / "briefing_important.pdf")

    mock_email_provider = MagicMock()
    mock_email_provider.fetch_important_emails.return_value = [
        {
            "id": "1",
            "sender": "Anna <annashavin@gmail.com>",
            "subject": "Pickup schedule",
            "date": datetime(2026, 8, 28, 8, 0),
            "body": "Please pick up the kids at 3pm.",
        }
    ]
    mock_email_provider.fetch_emails.return_value = [
        {
            "id": "2",
            "sender": "Punchbowl News",
            "subject": "Punchbowl AM",
            "date": datetime(2026, 8, 28, 7, 0),
            "body": "Congress returns today.",
        }
    ]

    sheet = ScreamsheetFactory.create_briefing_screamsheet(
        output_filename=out_pdf,
        subscriber_name="Peter",
        payload={},
        include_weather=False,
        include_email_news=True,
        important_senders=["annashavin@gmail.com"],
        email_provider=mock_email_provider,
        date=datetime(2026, 8, 28),
    )

    sections = sheet.build_sections()
    from screamsheet.renderers.briefing_back import TwoColumnBriefingBackSection
    back_sections = [s for s in sections if isinstance(s, TwoColumnBriefingBackSection)]
    assert len(back_sections) == 1
    back_sec = back_sections[0]
    assert back_sec.page_slot == "back"
    assert back_sec.news_section is not None
    assert back_sec.important_section is not None


def test_two_column_briefing_back_section_render_and_overflow():
    from screamsheet.renderers.briefing_back import TwoColumnBriefingBackSection
    from screamsheet.renderers.email_news import EmailNewsSection
    from screamsheet.renderers.important_emails import ImportantEmailsSection

    mock_news_provider = MagicMock()
    # 7 news items (more than max_left_news=5)
    mock_news_provider.fetch_emails.return_value = [
        {
            "id": f"news-{i}",
            "sender": f"News Source {i}",
            "subject": f"Headlines {i}",
            "date": datetime(2026, 8, 28, 7, i),
            "body": f"Details for headline {i}",
        }
        for i in range(1, 8)
    ]

    mock_important_provider = MagicMock()
    mock_important_provider.fetch_important_emails.return_value = [
        {
            "id": "imp-1",
            "sender": "School Office",
            "subject": "Parent Teacher Conference",
            "date": datetime(2026, 8, 28, 8, 0),
            "body": "Conferences will take place on Friday.",
        }
    ]

    mock_news_sum = MagicMock()
    mock_news_sum.generate_summary.side_effect = lambda data=None, **kw: f"Summary of {data.get('subject') if data else 'news'}"
    mock_imp_sum = MagicMock()
    mock_imp_sum.generate_summary.side_effect = lambda data=None, **kw: f"Notice: {data.get('subject') if data else 'notice'}"

    news_sec = EmailNewsSection(provider=mock_news_provider, date=datetime(2026, 8, 28), summarizer_class=lambda: mock_news_sum)
    important_sec = ImportantEmailsSection(important_senders=["office@school.org"], provider=mock_important_provider, date=datetime(2026, 8, 28), summarizer_class=lambda: mock_imp_sum)

    back_sec = TwoColumnBriefingBackSection(
        news_section=news_sec,
        important_section=important_sec,
        max_left_news=5,
    )
    assert back_sec.has_content() is True
    flowables = back_sec.render()
    assert len(flowables) == 1

    table = flowables[0]
    # table._cellvalues is [[left_flowables, "", right_flowables]]
    left_cells = table._cellvalues[0][0]
    right_cells = table._cellvalues[0][2]

    # Left column has first 5 news items
    left_text = " ".join(getattr(f, "text", "") for f in left_cells)
    assert "News Source 1" in left_text
    assert "News Source 5" in left_text
    assert "News Source 6" not in left_text

    # Right column has overflow news items (6 and 7) continuing OVER the important email
    right_text = " ".join(getattr(f, "text", "") for f in right_cells)
    assert "MORNING NEWS BRIEFING (CONT.)" in right_text
    assert "News Source 6" in right_text
    assert "News Source 7" in right_text
    assert "School Office" in right_text
    assert "Parent Teacher Conference" in right_text

    # Verify order in right column: overflow news comes BEFORE important emails
    idx_overflow = right_text.index("News Source 6")
    idx_important = right_text.index("School Office")
    assert idx_overflow < idx_important

    # Verify markdown output contains both sections
    md = back_sec.render_markdown()
    assert "News Source 1" in md
    assert "School Office" in md


def test_email_news_deduplication_latest_per_sender():
    from screamsheet.renderers.email_news import EmailNewsSection

    mock_provider = MagicMock()
    mock_provider.fetch_emails.return_value = [
        {
            "id": "1",
            "sender": "Politico",
            "sender_email": "editor@politico.com",
            "subject": "Politico Evening",
            "date": datetime(2026, 8, 28, 18, 0),
            "body": "Politico evening update.",
        },
        {
            "id": "2",
            "sender": "Punchbowl News",
            "sender_email": "newsletters@punchbowl.news",
            "subject": "Punchbowl PM",
            "date": datetime(2026, 8, 28, 16, 0),
            "body": "Punchbowl afternoon update.",
        },
        {
            "id": "3",
            "sender": "Politico",
            "sender_email": "editor@politico.com",
            "subject": "Politico Afternoon",
            "date": datetime(2026, 8, 28, 12, 0),
            "body": "Politico afternoon update.",
        },
        {
            "id": "4",
            "sender": "Politico",
            "sender_email": "editor@politico.com",
            "subject": "Politico Morning",
            "date": datetime(2026, 8, 28, 7, 0),
            "body": "Politico morning update.",
        },
        {
            "id": "5",
            "sender": "Punchbowl News",
            "sender_email": "newsletters@punchbowl.news",
            "subject": "Punchbowl AM",
            "date": datetime(2026, 8, 28, 6, 0),
            "body": "Punchbowl morning update.",
        },
    ]

    # Test with default latest_per_sender=True
    sec = EmailNewsSection(provider=mock_provider, date=datetime(2026, 8, 28))
    sec.fetch_data()
    assert len(sec.items) == 2
    assert sec.items[0]["subject"] == "Politico Evening"
    assert sec.items[1]["subject"] == "Punchbowl PM"

    # Test with latest_per_sender=False
    sec_all = EmailNewsSection(provider=mock_provider, date=datetime(2026, 8, 28), latest_per_sender=False)
    sec_all.fetch_data()
    assert len(sec_all.items) == 5


def test_important_emails_deduplication_latest_per_sender():
    from screamsheet.renderers.important_emails import ImportantEmailsSection

    mock_provider = MagicMock()
    mock_provider.fetch_important_emails.return_value = [
        {
            "id": "1",
            "sender": "Principal Smith",
            "sender_email": "admin@mainlineclassical.org",
            "subject": "Bus Route Update 2",
            "date": datetime(2026, 8, 28, 15, 0),
            "body": "Second bus update.",
        },
        {
            "id": "2",
            "sender": "Principal Smith",
            "sender_email": "admin@mainlineclassical.org",
            "subject": "Bus Route Update 1",
            "date": datetime(2026, 8, 28, 10, 0),
            "body": "First bus update.",
        },
        {
            "id": "3",
            "sender": "Anna Shavin",
            "sender_email": "annashavin@gmail.com",
            "subject": "Doctor Appointment",
            "date": datetime(2026, 8, 28, 9, 0),
            "body": "Reminder about appointment.",
        },
    ]

    # Test with default latest_per_sender=True
    sec = ImportantEmailsSection(
        important_senders=["mainlineclassical.org", "annashavin@gmail.com"],
        provider=mock_provider,
        date=datetime(2026, 8, 28),
    )
    sec.fetch_data()
    assert len(sec.items) == 2
    assert sec.items[0]["subject"] == "Bus Route Update 2"
    assert sec.items[1]["subject"] == "Doctor Appointment"

    # Test with latest_per_sender=False
    sec_all = ImportantEmailsSection(
        important_senders=["mainlineclassical.org", "annashavin@gmail.com"],
        provider=mock_provider,
        date=datetime(2026, 8, 28),
        latest_per_sender=False,
    )
    sec_all.fetch_data()
    assert len(sec_all.items) == 3


def test_gmail_provider_fetch_important_emails_unread_only():
    import email.message
    from datetime import timezone
    from screamsheet.providers.gmail_provider import GmailNewsProvider

    provider = GmailNewsProvider(username="test@gmail.com", app_password="secret_password")

    msg = email.message.EmailMessage()
    msg["Subject"] = "Urgent School Update"
    msg["From"] = "Principal <admin@mainlineclassical.org>"
    msg["Date"] = "Fri, 28 Aug 2026 10:00:00 -0400"
    msg.set_content("Dismissal is at 1pm today.")

    # 1. Default unread_only=True uses UNSEEN SINCE
    with patch("imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.select.return_value = ("OK", [b"1"])
        mock_imap.uid.side_effect = [
            ("OK", [b"201"]),
            ("OK", [(b"201 (RFC822 {100})", msg.as_bytes())]),
        ]

        emails = provider.fetch_important_emails(
            important_senders=["mainlineclassical.org"],
            since=datetime(2026, 8, 28, 15, 0, tzinfo=timezone.utc),
            lookback_hours=24,
        )
        assert len(emails) == 1
        assert emails[0]["subject"] == "Urgent School Update"
        mock_imap.uid.assert_any_call("SEARCH", None, 'UNSEEN SINCE "26-Aug-2026"')

    # 2. When unread_only=True and 0 unread messages exist, do NOT fall back to ALL
    with patch("imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.select.return_value = ("OK", [b"1"])
        mock_imap.uid.return_value = ("OK", [b""])

        emails = provider.fetch_important_emails(
            important_senders=["mainlineclassical.org"],
            since=datetime(2026, 8, 28, 15, 0, tzinfo=timezone.utc),
            lookback_hours=24,
            unread_only=True,
        )
        assert emails == []
        assert mock_imap.uid.call_count == 1
        mock_imap.uid.assert_called_once_with("SEARCH", None, 'UNSEEN SINCE "26-Aug-2026"')

    # 3. unread_only=False uses SINCE without UNSEEN
    with patch("imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.select.return_value = ("OK", [b"1"])
        mock_imap.uid.side_effect = [
            ("OK", [b"201"]),
            ("OK", [(b"201 (RFC822 {100})", msg.as_bytes())]),
        ]

        emails = provider.fetch_important_emails(
            important_senders=["mainlineclassical.org"],
            since=datetime(2026, 8, 28, 15, 0, tzinfo=timezone.utc),
            lookback_hours=24,
            unread_only=False,
        )
        assert len(emails) == 1
        mock_imap.uid.assert_any_call("SEARCH", None, 'SINCE "26-Aug-2026"')


def test_important_emails_unread_only_forwarding():
    from screamsheet.renderers.important_emails import ImportantEmailsSection

    mock_provider = MagicMock()
    mock_provider.fetch_important_emails.return_value = []

    sec_default = ImportantEmailsSection(
        important_senders=["mainlineclassical.org"],
        provider=mock_provider,
        date=datetime(2026, 8, 28),
    )
    sec_default.fetch_data()
    mock_provider.fetch_important_emails.assert_called_once_with(
        important_senders=["mainlineclassical.org"],
        since=datetime(2026, 8, 28),
        lookback_hours=24,
        unread_only=True,
    )

    mock_provider.reset_mock()
    sec_all = ImportantEmailsSection(
        important_senders=["mainlineclassical.org"],
        provider=mock_provider,
        date=datetime(2026, 8, 28),
        unread_only=False,
    )
    sec_all.fetch_data()
    mock_provider.fetch_important_emails.assert_called_once_with(
        important_senders=["mainlineclassical.org"],
        since=datetime(2026, 8, 28),
        lookback_hours=24,
        unread_only=False,
    )


def test_agenda_provider_sends_timezone():
    original_payload = {"default_start_location": "Bryn Mawr, PA"}
    provider = AgendaProvider(payload=original_payload, api_url="https://fake.url/api/agenda")

    with patch("requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.json.return_value = MOCK_AGENDA_DATA
        mock_resp.raise_for_status.return_value = None
        mock_post.return_value = mock_resp

        provider.get_day_agenda(datetime(2026, 11, 20))

        mock_post.assert_called_once()
        called_url = mock_post.call_args.args[0]
        called_json = mock_post.call_args.kwargs["json"]
        assert called_url == "https://fake.url/api/agenda?date=2026-11-20&tz=America%2FNew_York"
        assert called_json["timezone"] == "America/New_York"
        assert called_json["default_start_location"] == "Bryn Mawr, PA"
        # Caller payload dict should not be mutated
        assert "timezone" not in original_payload


def test_agenda_timezone_aware_response_no_double_conversion():
    """When random-task returns metadata.timezone='America/New_York', do NOT shift by -5h again."""
    from screamsheet.renderers.agenda import TwoColumnAgendaSection, resolve_response_timezone

    winter_dt = datetime(2026, 11, 20)
    assert resolve_response_timezone({"metadata": {"timezone": "America/New_York"}}).key == "America/New_York"
    assert resolve_response_timezone({"metadata": {}}).key == "UTC"
    assert resolve_response_timezone({}).key == "UTC"

    multi_day = [
        {
            "date": "2026-11-20",
            "metadata": {"timezone": "America/New_York", "total_events": 2, "total_tasks": 0},
            "agenda": [
                {
                    "id": "evt-dinner",
                    "type": "event",
                    "title": "Evening Dinner",
                    "time": "08:00 PM - 09:30 PM",
                    "start": "2026-11-21T01:00:00.000Z",
                    "end": "2026-11-21T02:30:00.000Z",
                    "allDay": False,
                    "accessory": "Address: 104 Main St (15 min drive time. Leave by 07:45 PM)",
                },
                {
                    "id": "evt-morning",
                    "type": "event",
                    "title": "Talk Money",
                    "time": "10:00 AM - 11:00 AM",
                    "start": "2026-11-20T15:00:00.000Z",
                    "end": "2026-11-20T16:00:00.000Z",
                    "allDay": False,
                },
            ],
            "sections": [],
        },
        {
            "date": "2026-11-21",
            "metadata": {"timezone": "America/New_York", "total_events": 1, "total_tasks": 0},
            "agenda": [
                {
                    "id": "evt-tmrw",
                    "type": "event",
                    "title": "Prime Winter Training",
                    "time": "10:00 AM - 11:30 AM",
                    "start": "2026-11-21T15:00:00.000Z",
                    "end": "2026-11-21T16:30:00.000Z",
                    "allDay": False,
                }
            ],
            "sections": [],
        },
    ]

    section = TwoColumnAgendaSection(
        date=winter_dt,
        multi_day_data=multi_day,
        upcoming_days=1,
        timezone="America/New_York",
    )

    md = section.render_markdown()
    # Morning event before evening event, and NO double -5h conversion
    assert "10:00 AM (1 hr) - Talk Money" in md
    assert "8:00 PM (1 hr 30 min) - Evening Dinner" in md
    assert "Leave by 7:45 PM" in md
    assert "Leave by 2:45 PM" not in md
    assert "10:00 AM (1 hr 30 min) - Prime Winter Training" in md
    assert md.index("Talk Money") < md.index("Evening Dinner")

    # Verify PDF left-column flowables also avoid double conversion
    left_flowables = section._build_left_column_flowables(multi_day[0], tomorrow_data=multi_day[1])
    rendered_text = " ".join(getattr(f, "text", "") for f in left_flowables)
    assert "10:00 AM (1 hr)" in rendered_text
    assert "8:00 PM (1 hr 30 min)" in rendered_text
    assert "Leave by 7:45 PM" in rendered_text
    assert "Leave by 2:45 PM" not in rendered_text


def test_agenda_timezone_aware_without_iso_timestamps():
    """Even if start/end ISO fields are omitted, metadata.timezone prevents double conversion."""
    from screamsheet.renderers.agenda import TwoColumnAgendaSection

    winter_dt = datetime(2026, 11, 20)
    multi_day = [
        {
            "date": "2026-11-20",
            "metadata": {"timezone": "America/New_York"},
            "agenda": [
                {
                    "id": "evt-1",
                    "type": "event",
                    "title": "Local Formatted Meeting",
                    "time": "07:00 PM - 08:00 PM",
                    "accessory": "Address: Gym (10 min drive time. Leave by 06:50 PM)",
                }
            ],
            "sections": [],
        }
    ]

    section = TwoColumnAgendaSection(date=winter_dt, multi_day_data=multi_day, upcoming_days=1)
    md = section.render_markdown()
    assert "7:00 PM (1 hr) - Local Formatted Meeting" in md
    assert "Leave by 6:50 PM" in md
    assert "2:00 PM" not in md
    assert "1:50 PM" not in md


def test_agenda_upcoming_days_zero_and_assignee_filtering():
    """upcoming_days=0 fetches 1 day, omits Tomorrow's Agenda, and filters homework per kid."""
    from screamsheet.components.briefing.agenda import AgendaComponent

    ref_dt = datetime(2026, 12, 8)
    day_payload = {
        "date": "2026-12-08",
        "metadata": {"timezone": "America/New_York"},
        "agenda": [
            {
                "id": "e1",
                "type": "event",
                "title": "Baseball Practice",
                "time": "04:30 PM - 06:00 PM",
            }
        ],
        "sections": [
            {
                "title": "Isaac",
                "tasks": [
                    {
                        "id": "hw-i1",
                        "title": "Latin Chapter 7",
                        "due": "2026-12-08",
                        "assignee": "Isaac",
                        "labels": [{"name": "Latin"}],
                    },
                    {
                        "id": "hw-i2",
                        "title": "Pre-Algebra Worksheet",
                        "due": "2026-12-10",
                        "assignee": "Isaac",
                        "labels": [{"name": "Math"}],
                    },
                ],
            },
            {
                "title": "Asher",
                "tasks": [
                    {
                        "id": "hw-a1",
                        "title": "Spelling Words",
                        "due": "2026-12-08",
                        "assignee": "Asher",
                        "labels": [{"name": "Reading"}],
                    }
                ],
            },
        ],
    }

    mock_provider = MagicMock()
    mock_provider.get_multi_day_agenda.return_value = [day_payload]

    isaac_agenda = AgendaComponent(
        date=ref_dt,
        provider=mock_provider,
        upcoming_days=0,
        assignee="Isaac",
        tasks_heading="HOMEWORK",
    )
    isaac_agenda.fetch_data()
    mock_provider.get_multi_day_agenda.assert_called_once_with(ref_dt, num_days=1)

    left_flowables = isaac_agenda._build_left_column_flowables(day_payload)
    left_texts = " ".join(getattr(f, "text", "") for f in left_flowables if hasattr(f, "text"))
    assert "TODAY'S AGENDA" in left_texts
    assert "TOMORROW'S AGENDA" not in left_texts
    assert "Baseball Practice" in left_texts

    right_flowables = isaac_agenda._build_right_column_flowables([], today_data=day_payload)
    right_texts = [getattr(f, "text", "") for f in right_flowables if hasattr(f, "text")]
    joined_right = " ".join(right_texts)
    assert "<b>HOMEWORK</b>" in right_texts
    assert "<b>Isaac</b>" not in right_texts  # Redundant subheader suppressed under HOMEWORK
    assert "Latin Chapter 7" in joined_right
    assert "Pre-Algebra Worksheet" in joined_right
    assert "Spelling Words" not in joined_right

    md = isaac_agenda.render_markdown()
    assert "## TODAY'S AGENDA" in md
    assert "TOMORROW'S AGENDA" not in md
    assert "NEXT" not in md
    assert "## HOMEWORK" in md
    assert "Latin Chapter 7" in md
    assert "Spelling Words" not in md


def test_comics_db_and_gocomics_provider_with_fallback(tmp_path):
    """GoComicsProvider resolves friendly names, uses `comics.search`, records in DB, and falls back."""
    import sys
    from PIL import Image as PILImage
    from screamsheet.db.comics_db import get_seen_strip_dates, is_strip_seen
    from screamsheet.providers.gocomics_provider import GoComicsProvider, resolve_comic_spec

    assert resolve_comic_spec("Calvin and Hobbes") == ("calvinandhobbes", "Calvin and Hobbes")
    assert resolve_comic_spec("Peanuts") == ("peanuts", "Peanuts")

    db_file = tmp_path / "test_comics.db"
    cache_dir = tmp_path / "comic_cache"

    fake_comics_mod = MagicMock()

    def _fake_search(endpoint: str, date: str):
        if date == "2026-12-08":
            raise ValueError("Strip not yet published for today")
        strip_obj = MagicMock()
        strip_obj.title = "Calvin and Hobbes"
        strip_obj.date = date
        strip_obj.url = f"https://www.gocomics.com/{endpoint}/{date.replace('-', '/')}"
        strip_obj.image_url = f"https://assets.amuniversal.com/{endpoint}_{date}.png"

        def _fake_download(dest_path: str):
            img = PILImage.new("RGB", (900, 280), (255, 255, 255))
            img.save(dest_path, format="PNG")

        strip_obj.download.side_effect = _fake_download
        return strip_obj

    fake_comics_mod.search.side_effect = _fake_search

    provider = GoComicsProvider(
        comic="Calvin and Hobbes",
        date=datetime(2026, 12, 8),
        db_path=db_file,
        cache_dir=cache_dir,
        fallback_lookback_days=3,
    )

    with patch.dict(sys.modules, {"comics": fake_comics_mod}):
        result = provider.get_comic(datetime(2026, 12, 8))

    assert result is not None
    assert result["endpoint"] == "calvinandhobbes"
    assert result["date"] == "2026-12-07"
    assert result["local_path"] is not None
    assert is_strip_seen("calvinandhobbes", "2026-12-07", db_path=db_file)
    assert "2026-12-07" in get_seen_strip_dates("calvinandhobbes", db_path=db_file)


def test_comic_component_rgba_transparency_and_kids_single_page_pdfs(tmp_path):
    """ComicComponent composites transparent PNGs onto white and generates 1-page PDFs for Isaac & Asher."""
    from PIL import Image as PILImage
    from screamsheet.components import (
        AgendaComponent,
        ComicComponent,
        CustomScreamsheet,
        WeatherComponent,
    )

    # Create a transparent RGBA comic image; transparent pixels must composite to white (255), not black (0)
    rgba_strip_path = tmp_path / "transparent_strip.png"
    rgba_img = PILImage.new("RGBA", (900, 285), (0, 0, 0, 0))
    # Draw a dark ink bar in the middle
    for x in range(100, 800):
        for y in range(120, 160):
            rgba_img.putpixel((x, y), (20, 20, 20, 255))
    rgba_img.save(rgba_strip_path, format="PNG")

    shared_day = {
        "date": "2026-12-08",
        "metadata": {"timezone": "America/New_York"},
        "agenda": [
            {"id": "1", "type": "event", "title": "School", "time": "08:00 AM - 03:15 PM"},
            {"id": "2", "type": "event", "title": "Practice", "time": "05:00 PM - 06:30 PM"},
        ],
        "sections": [
            {
                "title": "Isaac",
                "tasks": [
                    {"id": "i1", "title": "History Essay", "due": "2026-12-09", "assignee": "Isaac", "label": "History"},
                ],
            },
            {
                "title": "Asher",
                "tasks": [
                    {"id": "a1", "title": "Phonics Sheet", "due": "2026-12-08", "assignee": "Asher", "label": "Reading"},
                ],
            },
        ],
    }

    fake_weather_forecasts = [
        {"day": "Tue", "icon_url": "src/screamsheet/assets/weather/wi-day-sunny.png", "max_temp": 42, "min_temp": 29, "description": "Sunny"},
        {"day": "Wed", "icon_url": "src/screamsheet/assets/weather/wi-day-cloudy.png", "max_temp": 45, "min_temp": 31, "description": "Partly Cloudy"},
        {"day": "Thu", "icon_url": "src/screamsheet/assets/weather/wi-rain.png", "max_temp": 39, "min_temp": 33, "description": "Rain"},
        {"day": "Fri", "icon_url": "src/screamsheet/assets/weather/wi-day-sunny.png", "max_temp": 36, "min_temp": 25, "description": "Clear"},
        {"day": "Sat", "icon_url": "src/screamsheet/assets/weather/wi-day-sunny.png", "max_temp": 41, "min_temp": 28, "description": "Sunny"},
    ]

    for boy, comic_slug, comic_title in [
        ("Isaac", "peanuts", "Peanuts"),
        ("Asher", "calvinandhobbes", "Calvin and Hobbes"),
    ]:
        weather_comp = WeatherComponent(show_description=False, date=datetime(2026, 12, 8))
        weather_comp.data = fake_weather_forecasts

        agenda_comp = AgendaComponent(
            date=datetime(2026, 12, 8),
            multi_day_data=[shared_day],
            upcoming_days=0,
            assignee=boy,
            tasks_heading="HOMEWORK",
        )
        comic_comp = ComicComponent(
            comic=comic_slug,
            title=comic_title,
            date=datetime(2026, 12, 8),
            cache_dir=tmp_path,
            comic_data={
                "endpoint": comic_slug,
                "title": comic_title,
                "date": "2026-12-08",
                "img": f"https://www.gocomics.com/{comic_slug}/2026/12/08",
                "local_path": str(rgba_strip_path),
            },
        )

        out_pdf = tmp_path / f"{boy.lower()}_briefing.pdf"
        sheet = CustomScreamsheet(
            output_filename=str(out_pdf),
            screamsheet_title="Screamsheet",
            subtitle=f"{boy}'s Morning Briefing",
            components=[weather_comp, agenda_comp, comic_comp],
            date=datetime(2026, 12, 8),
        )
        pdf_path = sheet.generate()
        assert out_pdf.exists()
        assert len(sheet.packed_pages) == 1

        # Verify PDF literally has 1 page (/Type /Page count excluding /Type /Pages)
        pdf_bytes = out_pdf.read_bytes()
        import re as _re
        page_objs = _re.findall(rb"/Type\s*/Page\b", pdf_bytes)
        assert len(page_objs) == 1, f"Expected 1-page PDF for {boy}, got {len(page_objs)}"

    # Verify transparent corner pixel in generated _bw.png became white (255), not black (0)
    bw_path = tmp_path / "transparent_strip_bw.png"
    assert bw_path.exists()
    with PILImage.open(bw_path) as bw_check:
        assert bw_check.mode == "L"
        assert bw_check.getpixel((0, 0)) == 255
        assert bw_check.getpixel((400, 140)) < 50


def test_peanuts_search_provider_on_this_day_and_format_matching(tmp_path):
    """PeanutsSearchProvider picks an unseen 'On This Day' year matching weekday/Sunday format."""
    from datetime import date as dt_date
    from io import BytesIO
    from pathlib import Path
    from PIL import Image as PILImage
    from screamsheet.db.comics_db import is_strip_seen
    from screamsheet.providers.peanuts_provider import (
        PeanutsSearchProvider,
        build_on_this_day_candidates,
    )

    # Tuesday Dec 8 -> first candidates should all be non-Sundays
    weekday_cands = build_on_this_day_candidates(dt_date(2026, 12, 8))
    assert weekday_cands
    assert weekday_cands[0].month == 12 and weekday_cands[0].day == 8
    assert weekday_cands[0].weekday() != 6

    # Sunday Dec 13 -> first candidates should all be Sundays
    sunday_cands = build_on_this_day_candidates(dt_date(2026, 12, 13))
    assert sunday_cands
    assert sunday_cands[0].weekday() == 6

    buf = BytesIO()
    PILImage.new("L", (900, 190), 255).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.headers = {"Content-Type": "image/png"}
    mock_resp.content = png_bytes

    db_file = tmp_path / "peanuts.db"
    cache_dir = tmp_path / "peanuts_cache"
    prov = PeanutsSearchProvider(
        date=datetime(2026, 12, 8),
        db_path=db_file,
        cache_dir=cache_dir,
        rng_seed=42,
    )

    with patch("screamsheet.providers.peanuts_provider.requests.get", return_value=mock_resp) as mock_get:
        res1 = prov.get_comic(datetime(2026, 12, 8))
        assert res1 is not None
        assert res1["endpoint"] == "peanuts"
        assert res1["title"].startswith("Peanuts \u2014 December 8, 19")
        assert Path(res1["local_path"]).exists()
        assert is_strip_seen("peanuts", res1["date"], db_path=db_file)
        assert mock_get.call_count == 1

        # Re-running on the same day reuses the daily manifest without another HTTP call
        res2 = prov.get_comic(datetime(2026, 12, 8))
        assert res2 is not None
        assert res2["date"] == res1["date"]
        assert mock_get.call_count == 1


def test_calvin_hobbes_provider_page_splitter_and_chronological_progression(tmp_path):
    """CalvinHobbesProvider splits a 3-strip book page, drops bottom page numbers, and advances s1->s2->s3."""
    from io import BytesIO
    from PIL import Image as PILImage, ImageDraw
    from screamsheet.db.comics_db import is_strip_seen
    from screamsheet.providers.calvin_hobbes_provider import (
        CalvinHobbesProvider,
        split_page_into_strips,
    )

    # Synthetic 1224x1584 white book page with 3 stacked 320px-tall dark-bordered comic strips + tiny page number
    page = PILImage.new("L", (1224, 1584), 255)
    draw = ImageDraw.Draw(page)
    for y0 in (160, 580, 1000):
        draw.rectangle([70, y0, 1150, y0 + 320], outline=10, width=8)
        draw.line([70, y0 + 160, 1150, y0 + 160], fill=30, width=4)
    # Tiny 12px-tall page number 35px below strip 3 — must be discarded
    draw.rectangle([590, 1365, 634, 1377], fill=10)

    strips = split_page_into_strips(page)
    assert len(strips) == 3
    for crop in strips:
        w, h = crop.size
        assert 1050 <= w <= 1120
        assert 315 <= h <= 345

    buf = BytesIO()
    page.save(buf, format="JPEG")
    jpeg_bytes = buf.getvalue()

    def _fake_get(url: str, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status.return_value = None
        if "entities/Comic" in url:
            resp.json.return_value = [
                {"id": "p1", "strip_number": 1.0, "image_url": "https://base44.app/fake_page_1.jpg"},
            ]
        else:
            resp.content = jpeg_bytes
        return resp

    db_file = tmp_path / "ch.db"
    cache_dir = tmp_path / "ch_cache"
    prov = CalvinHobbesProvider(db_path=db_file, cache_dir=cache_dir)

    with patch("screamsheet.providers.calvin_hobbes_provider.requests.get", side_effect=_fake_get) as mock_get:
        d1 = prov.get_comic(datetime(2026, 12, 8))
        d2 = prov.get_comic(datetime(2026, 12, 9))
        d3 = prov.get_comic(datetime(2026, 12, 10))

    assert d1 is not None and d1["date"] == "p001_s1"
    assert d2 is not None and d2["date"] == "p001_s2"
    assert d3 is not None and d3["date"] == "p001_s3"
    assert is_strip_seen("calvinandhobbes", "p001_s1", db_path=db_file)
    assert is_strip_seen("calvinandhobbes", "p001_s2", db_path=db_file)
    assert is_strip_seen("calvinandhobbes", "p001_s3", db_path=db_file)
    # Only 2 HTTP calls total across 3 days: 1 catalog fetch + 1 page image download!
    assert mock_get.call_count == 2


def test_extract_remember_notes():
    from screamsheet.components.briefing.agenda import extract_remember_notes

    assert extract_remember_notes(None) == []
    assert extract_remember_notes("") == []
    assert extract_remember_notes("Join Zoom Meeting https://zoom.us/j/123456\nPasscode: 999") == []
    assert extract_remember_notes("Please remember: mid-sentence should not match") == []

    # Inline single-line (case-insensitive)
    assert extract_remember_notes("Flight AA 100\nremember: Passports, chargers") == [
        "Passports, chargers"
    ]

    # Multi-line plain text & bullets + auto-generated Google Meet footer cutoff
    desc_multiline = (
        "Confirmation #ABC123\n\n"
        "REMEMBER:\n"
        "- Passports\n"
        "* Phone chargers\n"
        "PB&J & snacks <3\n\n"
        "-::~:~::~:~:~:~:~:~:~:~:~:~:~:~::~:~::-\n"
        "Join with Google Meet: https://meet.google.com/abc-defg-hij"
    )
    assert extract_remember_notes(desc_multiline) == [
        "Passports",
        "Phone chargers",
        "PB&J & snacks <3",
    ]

    # Google Calendar HTML formatting
    desc_html = (
        "<p>Hotel check-in 3pm</p>"
        "<p><b>Remember:</b></p>"
        "<ul><li>Swimsuits</li><li>Sunscreen &amp; hats</li></ul>"
    )
    assert extract_remember_notes(desc_html) == ["Swimsuits", "Sunscreen & hats"]


def test_agenda_renders_remember_notes_pdf_and_markdown(tmp_path):
    from screamsheet.components.briefing.agenda import AgendaComponent

    ref_dt = datetime(2026, 12, 26)
    multi_day = [
        {
            "date": "2026-12-26",
            "metadata": {"timezone": "America/New_York"},
            "agenda": [
                {
                    "id": "evt-standup",
                    "type": "event",
                    "title": "Morning Standup",
                    "time": "09:00 AM - 09:30 AM",
                    "description": "Join Zoom Meeting https://zoom.us/j/999999",
                },
                {
                    "id": "evt-trip",
                    "type": "event",
                    "title": "Family Road Trip",
                    "time": "All Day",
                    "allDay": True,
                    "accessory": "Address: Cape May, NJ",
                    "description": (
                        "Hotel Confirmation #4412\n"
                        "Remember:\n"
                        "- Passports & IDs\n"
                        "- Phone chargers <3"
                    ),
                },
            ],
            "sections": [],
        },
        {
            "date": "2026-12-27",
            "metadata": {"timezone": "America/New_York"},
            "agenda": [
                {
                    "id": "evt-dinner",
                    "type": "event",
                    "title": "Beach Dinner",
                    "time": "06:00 PM - 07:30 PM",
                    "description": "remember: Bring gift card",
                }
            ],
            "sections": [],
        },
    ]

    agenda = AgendaComponent(
        date=ref_dt,
        multi_day_data=multi_day,
        upcoming_days=1,
        timezone="America/New_York",
    )

    md = agenda.render_markdown()
    assert "zoom.us" not in md
    assert "Hotel Confirmation" not in md
    assert "**Remember:**\n- Passports & IDs\n- Phone chargers <3" in md
    assert "**Remember:** Bring gift card" in md

    # Full PDF build ensures ReportLab XML escaping handles '&' and '<3' cleanly
    out_pdf = str(tmp_path / "trip_briefing.pdf")
    sheet = MorningBriefingScreamsheet(
        output_filename=out_pdf,
        include_weather=False,
        include_xkcd=False,
        include_email_news=False,
        date=ref_dt,
    )
    with patch.object(AgendaProvider, "get_multi_day_agenda", return_value=multi_day):
        generated = sheet.generate()
        assert generated == out_pdf


def test_wrong_hands_provider_rss_unseen_selection_and_pagination(tmp_path):
    """WrongHandsProvider parses WordPress/ComicRSS feeds, skips avatars & seen strips, and paginates."""
    from io import BytesIO
    from PIL import Image as PILImage
    from screamsheet.components.briefing.comic import ComicComponent
    from screamsheet.db.comics_db import is_strip_seen
    from screamsheet.providers.gocomics_provider import resolve_comic_spec
    from screamsheet.providers.wrong_hands_provider import WrongHandsProvider

    assert resolve_comic_spec("Wrong Hands") == ("wronghands", "Wrong Hands")
    assert resolve_comic_spec("wrong-hands") == ("wronghands", "Wrong Hands")

    comp = ComicComponent(comic="Wrong Hands", cache_dir=tmp_path)
    assert isinstance(comp.provider, WrongHandsProvider)
    assert comp.max_height == 290.0

    buf = BytesIO()
    PILImage.new("RGB", (604, 755), (255, 255, 255)).save(buf, format="JPEG")
    jpg_bytes = buf.getvalue()

    rss_page_1 = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
      <channel>
        <title>Wrong Hands</title>
        <item>
          <title>Wrong Hands -- No more comics from gocomics</title>
          <link>https://www.comicsrss.com</link>
          <pubDate>Tue, 24 Jun 2025 07:00:00 GMT</pubDate>
          <description><![CDATA[<p>Halted GoComics feeds.</p>]]></description>
        </item>
        <item>
          <title>The Twelve Days of Austen</title>
          <link>https://wronghands1.com/2026/12/25/the-twelve-days-of-austen/</link>
          <pubDate>Fri, 25 Dec 2026 12:56:28 +0000</pubDate>
          <content:encoded><![CDATA[
            <img src="https://0.gravatar.com/avatar/abc?s=96" />
            <img src="https://wronghands1.com/wp-content/uploads/2026/12/the-twelve-days-of-austen.jpg?w=604" />
          ]]></content:encoded>
        </item>
      </channel>
    </rss>"""

    rss_page_2 = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Wrong Hands</title>
        <item>
          <title>Deus Vult</title>
          <link>https://wronghands1.com/2026/11/17/deus-vult/</link>
          <pubDate>Tue, 17 Nov 2026 12:37:38 +0000</pubDate>
          <description><![CDATA[
            <p><img src="https://wronghands1.com/wp-content/uploads/2026/11/deus-vult.jpg?w=754" /></p>
          ]]></description>
        </item>
      </channel>
    </rss>"""

    def _fake_get(url: str, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if "paged=2" in url:
            resp.text = rss_page_2
        elif url.endswith("/feed/"):
            resp.text = rss_page_1
        elif url.endswith(".jpg"):
            # Must have stripped ?w=604 / ?w=754
            assert "?" not in url
            resp.content = jpg_bytes
        else:
            resp.status_code = 404
            resp.text = ""
        return resp

    db_file = tmp_path / "wh.db"
    cache_dir = tmp_path / "wh_cache"
    prov = WrongHandsProvider(db_path=db_file, cache_dir=cache_dir, max_pages=3)

    with patch("screamsheet.providers.wrong_hands_provider.requests.get", side_effect=_fake_get) as mock_get:
        # Day 1: picks page 1 comic, skipping notice & gravatar, stripping ?w=604
        d1 = prov.get_comic(datetime(2026, 12, 28))
        assert d1 is not None
        assert d1["date"] == "2026-12-25"
        assert d1["title"] == "Wrong Hands \u2014 The Twelve Days of Austen"
        assert d1["img"] == "https://wronghands1.com/wp-content/uploads/2026/12/the-twelve-days-of-austen.jpg"
        assert is_strip_seen("wronghands", "2026-12-25", db_path=db_file)
        calls_after_d1 = mock_get.call_count

        # Same-day re-run reuses daily manifest with zero HTTP requests
        d1_again = prov.get_comic(datetime(2026, 12, 28))
        assert d1_again is not None and d1_again["date"] == "2026-12-25"
        assert mock_get.call_count == calls_after_d1

        # Day 2 (no new post on page 1): walks to ?paged=2 and serves next unseen comic
        d2 = prov.get_comic(datetime(2026, 12, 29))
        assert d2 is not None
        assert d2["date"] == "2026-11-17"
        assert d2["title"] == "Wrong Hands \u2014 Deus Vult"
        assert is_strip_seen("wronghands", "2026-11-17", db_path=db_file)







