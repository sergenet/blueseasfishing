#!/usr/bin/env python3
"""
send-outreach.py - send the widget-outreach pitches from the site's OWN
Namecheap mailbox (contact@blueseasfishing.com) over SMTP, and update
internal-docs/outreach-tracker.xlsx only for emails the server actually
accepted (the tracker previously showed "sent" for mail that never left -
this script closes that hole).

Credentials are read from the git-ignored .env NEXT TO THIS FILE, with
mail_creds.py as a fallback:

    MAIL_HOST = "mail.blueseasfishing.com"    # cPanel SMTP host
    MAIL_PORT = 465                           # 465 = implicit SSL, 587 = STARTTLS
    MAIL_USE_SSL = true                       # false when using port 587
    MAIL_USER = "contact@blueseasfishing.com" # the mailbox, not the cPanel username
    BSF_MAIL_PASS = "..."                     # the MAILBOX password (not FTP)

Never paste the password into chat and never commit .env.

Usage:
    python send-outreach.py                   # DRY RUN - prints pending emails
    python send-outreach.py --limit 10        # DRY RUN - first 10 pending emails
    python send-outreach.py --send --limit 10 # dispatch next 10 unsent emails (recommended/day)
    python send-outreach.py --send            # dispatch all pending emails
"""

import os
import sys
import time
import smtplib
import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

BASE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- credentials
def _env_value(key: str, default: str = "") -> str:
    """One KEY=value from the git-ignored .env beside this script, or the env."""
    value = os.environ.get(key, "")
    if value:
        return value
    try:
        for line in (BASE / ".env").read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return default


def _credentials():
    """.env first (current password), mail_creds.py only as a legacy fallback."""
    host = _env_value("MAIL_HOST", "mail.blueseasfishing.com")
    user = _env_value("MAIL_USER", "contact@blueseasfishing.com")
    port = int(_env_value("MAIL_PORT", "465"))
    use_ssl = _env_value("MAIL_USE_SSL", "true").lower() not in ("0", "false", "no")
    pwd = _env_value("BSF_MAIL_PASS")
    if not pwd:
        try:
            from mail_creds import (MAIL_HOST as h, MAIL_PORT as p,
                                    MAIL_USE_SSL as u, MAIL_USER as m,
                                    MAIL_PASSWORD as pw)
            host, port, use_ssl, user, pwd = h, int(p), bool(u), m, pw
        except ImportError:
            sys.exit("No mailbox credentials found. Add BSF_MAIL_PASS to .env beside\n"
                     "this script (never commit it, never paste it in chat).")
    if not str(pwd).strip():
        sys.exit("BSF_MAIL_PASS is empty. Put the contact@ mailbox password in .env\n"
                 "beside this script and try again.")
    return host, port, use_ssl, user, pwd


MAIL_HOST, MAIL_PORT, MAIL_USE_SSL, MAIL_USER, MAIL_PASSWORD = _credentials()

# ------------------------------------------------------------------- messages

# Bodies are the BATCH 3 drafts from internal-docs/WIDGET-OUTREACH.md
# (HTTP-verified live sites & emails, personalized, demo-first, no "free"
# in the subject - per the Sep 28 post-mortem). Ordered Tier 1 (personal
# captain/owner/club inboxes #1-15) then Tier 2 (#16-25).
OUTREACH = [
    {
        "site": "The Fishes of North Carolina (NC)",
        "to": "fishesofnc@gmail.com",
        "subject": "Interactive photo fish-ID box for NCFishes.com readers",
        "body": "Hi NCFishes team,\n\nYour site is one of the best state fish references online — covering both freshwater and marine species across North Carolina. We built a companion AI fish-ID tool that lets readers upload a catch photo and get the likely species in seconds, linked into full profiles for 548 species. Demo takes 30 seconds:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML, we host and maintain everything on our side, and there is no signup or API key. The only price is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nWant me to send a quick version styled to match ncfishes.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "San Diego Fishing Co. (San Diego CA)",
        "to": "nick@sandiegofishing.co",
        "subject": "The \"what rockfish was that?\" question on your San Diego trips",
        "body": "Hi Capt. Nick,\n\nBetween offshore tuna, yellowtail, and San Diego rockfish/bottomfish, half the fun for charter guests is figuring out what just came over the rail. We built an AI fish-ID tool that answers it from any catch photo in seconds, plus bait tips and full profiles for 548 species. Quick 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt drops onto your site with two lines of HTML — we host and maintain everything, no signup needed. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the widget.\n\nWant me to style a version to match sandiegofishing.co? Takes me a minute and it's yours to paste in.\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Sir Walleye Charters (Lorain OH - Lake Erie)",
        "to": "captainkris@sirwalleyecharters.com",
        "subject": "Instant fish IDs for your Lake Erie charter guests",
        "body": "Hi Capt. Kris,\n\nRunning Lake Erie walleye charters out of Lorain, I'm sure guests constantly ask about every sheephead, white bass, perch, or steelhead that hits alongside the walleye. We built a photo fish-ID tool that names the species in seconds and links to full profiles across 548 freshwater and saltwater fish. Demo takes 30 seconds:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds right on your site with two lines of HTML — we host everything, no API key or signup. The only price is a small \"Powered by Blue Seas Fishing\" attribution line.\n\nHappy to tailor the colors to match sirwalleyecharters.com if you want to try it.\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Tx Fishing Charters (Rockport / Port Aransas TX)",
        "to": "capttim@txfishingcharters.com",
        "subject": "Photo fish-ID box for your Rockport & Aransas Bay clients",
        "body": "Hi Capt. Tim,\n\nFishing the shallow bays around Rockport, Aransas Pass, and Corpus Christi brings up way more than just redfish and speckled trout — and guests always wonder what the surprise catches are. We built an AI fish-ID tool where anglers upload a catch photo and get the species plus bait notes in seconds (548 species covered). Try it here (30 seconds):\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt adds to your site with two lines of HTML; we host and maintain everything on our end, no signup. The only cost is a small attribution line inside the widget.\n\nWant me to build a snippet matched to txfishingcharters.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Chicago Fishing Charters / Massive Confusion (Chicago IL)",
        "to": "call2fish@confusioncharters.com",
        "subject": "Chinook vs. coho vs. lake trout IDs for Massive Confusion guests",
        "body": "Hi team,\n\nOut of Montrose Harbor on Lake Michigan, telling Chinook, coho, rainbow, and brown trout apart is the #1 question charter guests ask when they look back at their trip photos. We built an AI fish-ID tool that names the species from any catch photo in seconds, linked to 548 detailed profiles. Demo takes 30 seconds:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt drops onto your site with two lines of HTML — we host everything, no signup or maintenance on your side. The only price is a small \"Powered by Blue Seas Fishing\" line inside it.\n\nWant me to style a version to match chicagofishingcharters.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Cambo Fishing Charters (Cape Cod MA)",
        "to": "cmfaria2003@gmail.com",
        "subject": "Instant fish-ID box for your Cape Cod species lineup",
        "body": "Hi Capt. Cam,\n\nYour Cape Cod trips cover an awesome spread — bluefin, stripers, black sea bass, fluke, tautog, cod, and haddock — and clients love looking up what they caught after a trip. We built a photo fish-ID tool that identifies catches in seconds with bait tips and full profiles for 548 species. Quick 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML; we host and maintain everything on our servers, no account needed. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nWant me to send a version styled to match cambofishingcharters.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "North Pacific Saltwater (Sitka AK)",
        "to": "northpacificsaltwater@gmail.com",
        "subject": "Quick salmon & rockfish IDs for your Sitka charter guests",
        "body": "Hi Capt. Jon,\n\nBetween king and silver salmon, halibut, lingcod, and all the Alaska rockfish species off Sitka, guests always head home with photos asking \"what was that one again?\" We built an AI fish-ID tool that answers in seconds from any photo, linked to 548 species profiles. Try the 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt lives on your site as a lightweight embed — two lines of HTML, we host everything, zero signup. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the widget.\n\nHappy to match it to northpacificsaltwater.com's colors if you'd like to see it.\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Fat Otter Fishing Charter (Sekiu WA)",
        "to": "1johndickson@gmail.com",
        "subject": "Photo fish-ID tool for your Sekiu salmon & bottomfish clients",
        "body": "Hi Capt. John,\n\nFamilies fishing out of Sekiu for salmon, halibut, and rockfish always end up with a camera roll full of catches they want to identify later. We built an AI fish-ID tool that names the species from a photo in seconds, plus bait tips and full profiles for 548 species. Demo takes 30 seconds:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds on your site with two lines of HTML — we host and maintain everything, no API key or signup. The only price is a small \"Powered by Blue Seas Fishing\" attribution line.\n\nWant me to tailor the colors to match fatotterfishing.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Big Dan's Fishing Charters (Homer AK)",
        "to": "bigdansfishing@gmail.com",
        "subject": "Instant catch IDs for your Homer, Alaska charter guests",
        "body": "Hi Dan and Sarah,\n\nGuests coming off full-day and overnight Homer trips for halibut, salmon, and bottomfish love identifying every species they landed once they're back at the dock. We built an AI fish-ID widget that names the species from any catch photo in seconds, linking to 548 profiles. Try the 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt drops onto your site with two lines of HTML — we host and maintain everything, no signup needed. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nWant me to build a styled snippet for bigdansfishing.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Angler Guide Service (Port Aransas TX)",
        "to": "richard.stroud@ymail.com",
        "subject": "Quick fish-ID widget for your Port Aransas bay trips",
        "body": "Hi Capt. Richard,\n\nWith 23+ years guiding Port Aransas waters, you've probably answered \"what fish is that?\" ten thousand times for clients pulling up surprises alongside redfish and trout. We built an AI fish-ID tool that answers right on your website: upload a catch photo, get the species in seconds plus profiles for 548 fish. 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML — we host everything on our side, no signup or maintenance. The only price is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nWant me to match it to anglerguideservice.com's layout?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "The Fish Guide Service (Port Aransas TX)",
        "to": "thefishguidetx2@gmail.com",
        "subject": "The \"what did we catch?\" box for Port Aransas anglers",
        "body": "Hi there,\n\nYour Port Aransas inshore trips put visitors on redfish, speckled trout, flounder, and plenty of bonus Gulf Coast species they've never seen before. We built a photo fish-ID tool that lets site visitors upload any catch photo and get the species plus bait notes in seconds (548 species database). Demo takes 30 seconds:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML; we host and maintain everything, no signup needed. The only cost is a small \"Powered by Blue Seas Fishing\" line inside it.\n\nHappy to tailor the styling to match thefishguidetx.com if you're interested.\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Frazier's Guide Service (Galveston TX)",
        "to": "ralph2fish@aol.com",
        "subject": "Photo fish IDs for your Galveston Bay & offshore guests",
        "body": "Hi Capt. Ralph,\n\nBetween Galveston Bay inshore species and offshore deep-sea runs, guests come back with photos of fish they can't always name later. We built an AI fish-ID widget that identifies catch photos in seconds and links to full profiles for 548 species. Quick 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt adds to your site with two lines of HTML — we host everything on our servers, no account or API key. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nWant me to put together a version styled for fraziersguideservice.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Coast 2 Coast Sportfishing (San Diego CA)",
        "to": "coast2coastsportfishing@gmail.com",
        "subject": "Instant catch IDs for your San Diego sportfishing site",
        "body": "Hi team,\n\nSan Diego trips turn up such a mix — yellowtail, calico bass, dorado, tuna, and a dozen different rockfish — and clients love checking what they caught once they're back on shore. We built an AI fish-ID tool that names the species from any catch photo in seconds (548 species covered). Try the 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds right on your site with two lines of HTML; we host and maintain everything, no signup. The only cost is a small attribution line inside the widget.\n\nWant me to style a snippet to match coast2coastsportfishing.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Fish Venice Adventures (Venice LA)",
        "to": "veniceadventuresinc@gmail.com",
        "subject": "Photo fish-ID tool for your Venice, LA marsh & offshore trips",
        "body": "Hi team,\n\nBetween the Venice marshes and the offshore rigs, guests catch an incredible variety of species — and always ask what some of the reef and bay fish were. We built an AI fish-ID tool that answers from any catch photo in seconds, plus bait tips and full profiles for 548 species. Demo takes 30 seconds:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML, we host everything on our side, and there's no signup or API key. The only price is a small \"Powered by Blue Seas Fishing\" line inside the widget.\n\nHappy to match it to fishveniceadventures.com's colors if you'd like.\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Fairfield Harbour Fishing Club (New Bern NC)",
        "to": "fhfishingclub@yahoo.com",
        "subject": "Photo fish-ID tool for Fairfield Harbour Fishing Club members",
        "body": "Hi Fairfield Harbour Fishing Club team,\n\nI came across your club site and thought your members might enjoy a quick tool we built: upload any catch photo and it identifies the fish in seconds, with bait tips and full profiles across 548 freshwater and saltwater species. Demo takes 30 seconds:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt can live right on your club website with two lines of HTML — we host and maintain everything on our servers, no account or signup needed. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nWant me to send a version matched to fishingclub-fh.com's colors?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Port Aransas Fishing Guide Network (Port Aransas TX)",
        "to": "info@portaransasfishingtx.com",
        "subject": "Interactive fish-ID box for your Port Aransas pier & charter guides",
        "body": "Hi team,\n\nYour independent Port Aransas fishing guide — especially the pier-by-pier notes and local species coverage — is super practical for visiting anglers. We built an AI fish-ID tool that fits right alongside guides like yours: readers upload a catch photo and get the species in seconds, linked to 548 full profiles. 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML; we host and maintain everything, no API key or signup. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the widget.\n\nWant me to tailor the styling to match portaransasfishingtx.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Apalachicola Fishing Company (Apalachicola FL)",
        "to": "info@apalachicolafishingcompany.com",
        "subject": "Reef & offshore fish IDs for your Apalachicola charter guests",
        "body": "Hi Capt. Ryan,\n\nOffshore trips out of Apalachicola pull up so many Gulf reef species — grouper, snapper, triggerfish, amberjack, tuna, and wahoo — that clients always want to double-check what they caught. We built a photo fish-ID widget that names the species in seconds and links to 548 full profiles. Quick 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML; we host everything on our end, no signup required. The only price is a small \"Powered by Blue Seas Fishing\" attribution line.\n\nWant me to style a version to match apalachicolafishingcompany.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Native Fishing Charters (Crystal River FL)",
        "to": "info@nativechartersfl.com",
        "subject": "Instant catch IDs for your family & offshore Gulf trips",
        "body": "Hi team,\n\nBetween inshore flats, nearshore reefs, and deep-sea runs, families on your boats see a huge mix of Florida Gulf species — and kids especially love figuring out what they just caught. We built an AI fish-ID tool that names any catch from a photo in seconds, linked to 548 species profiles. 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds on your site with two lines of HTML; we host and maintain everything, no signup needed. The only cost is a small \"Powered by Blue Seas Fishing\" line inside it.\n\nHappy to tailor the colors to match nativechartersfl.com if you're interested.\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Got Stryper Charters (Chatham / Cape Cod MA)",
        "to": "info@gotstryper.com",
        "subject": "Quick photo fish-ID widget for your Chatham charter site",
        "body": "Hi team,\n\nAnglers fishing Chatham and Cape Cod waters for striped bass, bluefish, and coastal bottomfish love looking up the species they caught after a trip. We built an AI fish-ID tool that answers from any catch photo in seconds, plus bait tips and 548 full species profiles. Try the 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt drops onto your site with two lines of HTML — we host everything, zero signup or maintenance on your side. The only cost is a small attribution line inside the widget.\n\nWant me to send a version matched to gotstryper.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Talon Charters (Michigan - Lake Michigan & Lake Erie)",
        "to": "info@taloncharters.com",
        "subject": "Great Lakes fish-ID box for your Lake Michigan & Erie trips",
        "body": "Hi team,\n\nRunning charters on both Lake Michigan and Lake Erie means guests are landing salmon, trout, walleye, and perch — and constantly asking how to tell them apart in their photos. We built an AI fish-ID tool that identifies catches in seconds and links to 548 full species profiles. Quick 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML; we host and maintain everything, no signup needed. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nWant me to build a snippet styled to match taloncharters.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Seaforth Sportfishing (San Diego CA)",
        "to": "info@seaforthlanding.com",
        "subject": "Photo fish-ID tool for Seaforth's daily fish count & trip pages",
        "body": "Hi Seaforth team,\n\nOn half-day, Coronado Islands, and offshore trips out of Mission Bay, first-time passengers always ask what half the rockfish, bass, and pelagics in their photos are. We built an AI fish-ID tool that names any catch from a photo in seconds, linked to 548 detailed profiles. 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML — we host everything on our side, no API key or signup. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the widget.\n\nHappy to tailor a version styled for seaforthlanding.com if you'd like to test it.\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "On a Mission Fishin' Charters (Venice LA)",
        "to": "info@redfishingvenice.com",
        "subject": "Instant catch IDs for your Venice, LA redfish & offshore guests",
        "body": "Hi team,\n\nGuests fishing Venice for bull reds, trout, and offshore Gulf species always end up with mystery catches in their photo rolls. We built an AI fish-ID widget that names the species from any catch photo in seconds, with bait notes and 548 full profiles. Quick 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt drops onto your site with two lines of HTML — we host everything on our servers, no signup required. The only price is a small \"Powered by Blue Seas Fishing\" attribution line.\n\nWant me to match it to onamissionfishin.com's colors?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "FishNFL / Chasing Tails Charters (Tampa FL)",
        "to": "info@fishnfl.com",
        "subject": "The \"what did we catch?\" box for your Tampa Bay species guides",
        "body": "Hi Capt. Jason,\n\nYour Tampa Bay inshore and nearshore species guides are exactly where visiting anglers wonder \"what was that fish we just boated?\" We built an AI fish-ID tool that answers right on the page — upload a catch photo, get the species in seconds plus bait tips and full profiles for 548 species. Demo takes 30 seconds:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML, we host and maintain everything on our side, and there is no signup or API key. The only price is a small \"Powered by Blue Seas Fishing\" line inside it.\n\nWant me to style a snippet to match fishnfl.com?\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "Hubbard's Marina (John's Pass, Madeira Beach FL)",
        "to": "info@hubbardsmarina.com",
        "subject": "Instant fish IDs for Hubbard's Marina fishing reports",
        "body": "Hi Capt. Dylan,\n\nWith four generations running Madeira Beach deep-sea trips, your fishing reports draw tons of anglers asking \"what was that reef fish we caught?\" We built an AI fish-ID tool that answers right on your page: upload a photo, get the species plus bait notes and full profiles for 548 fish (groupers, snappers, sharks included). 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML; we host everything on our servers, no signup required. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nHappy to tailor the styling to match hubbardsmarina.com if you're interested.\n\nSerge\nBlue Seas Fishing"
    },
    {
        "site": "North Texas Fishing Addicts (club site)",
        "to": "info@northtexasfishingaddicts.com",
        "subject": "Interactive photo fish-ID box for your North Texas fish-ID page",
        "body": "Hi team,\n\nYour North Texas fish identification page is a handy reference for local anglers. We built a photo fish-ID tool that would sit naturally right alongside it: readers upload a catch photo and get the species in seconds, plus bait tips and links to 548 profiles (largemouth, Guadalupe, white bass, catfish — all covered). 30-second demo:\nhttps://www.blueseasfishing.com/fish-id-widget.html\n\nIt embeds with two lines of HTML; we host and maintain everything, no API key or signup. The only cost is a small \"Powered by Blue Seas Fishing\" line inside the box.\n\nWant me to tailor the snippet to match northtexasfishingaddicts.com?\n\nSerge\nBlue Seas Fishing"
    }
]

TRACKER = BASE / "internal-docs" / "outreach-tracker.xlsx"
SENT_DIR = BASE / "internal-docs" / "sent-log"


def already_sent_emails():
    """Return set of lowercase emails already marked 'sent' in the tracker."""
    sent = set()
    try:
        import openpyxl
        wb = openpyxl.load_workbook(TRACKER, read_only=True)
        ws = wb["Tracker"]
        for row in ws.iter_rows(min_row=2, values_only=True):
            email_val = row[4] if len(row) > 4 else None
            status_val = row[8] if len(row) > 8 else None
            if email_val and str(status_val or "").strip().lower().startswith(("sent", "bounced")):
                sent.add(str(email_val).strip().lower())
        wb.close()
    except Exception:
        pass
    return sent


def render(msg):
    m = EmailMessage()
    domain = MAIL_USER.split("@")[-1] if "@" in MAIL_USER else "blueseasfishing.com"
    m["Subject"] = msg["subject"]
    m["From"] = MAIL_USER
    m["To"] = msg["to"]
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=domain)
    m.set_content(msg["body"], subtype="plain", charset="utf-8")
    return m


def save_local_copy(mime, site):
    """Keep a .eml copy on this computer so there's always a local record."""
    try:
        SENT_DIR.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in site)[:60]
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        p = SENT_DIR / f"{stamp}-{safe}.eml"
        p.write_bytes(mime.as_bytes())
        print(f"    local copy saved: internal-docs\\sent-log\\{p.name}")
    except Exception as e:
        print(f"    (local copy could not be saved: {e})")


def save_server_sent_copy(mime):
    """Append the message to the mailbox's Sent folder over IMAP, so it shows
    up in webmail / your phone exactly like an email you sent by hand."""
    import imaplib
    try:
        imap = imaplib.IMAP4_SSL(MAIL_HOST)
        imap.login(MAIL_USER, MAIL_PASSWORD)
    except Exception as e:
        print(f"    (server Sent copy skipped - IMAP login failed: {e})")
        return False
    try:
        for folder in ("INBOX.Sent", "Sent", "Sent Items", "[Gmail]/Sent Mail"):
            try:
                typ, _ = imap.append(
                    folder, "\\Seen",
                    imaplib.Time2Internaldate(time.time()),
                    mime.as_bytes(),
                )
                if typ == "OK":
                    print("    copy filed in the server Sent folder")
                    return True
            except Exception:
                continue
        print("    (server Sent copy skipped - no Sent folder found on the server)")
        return False
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def mark_tracker(msg):
    """Flip the matching row to sent - only called after SMTP accepted it.
    Matches by exact Email (col E) first, falling back to exact Site (col B)."""
    try:
        import openpyxl
    except ImportError:
        print("  (openpyxl missing - update the tracker by hand)")
        return
    wb = openpyxl.load_workbook(TRACKER)
    ws = wb["Tracker"]
    today = datetime.date.today().isoformat()
    target_email = msg["to"].strip().lower()
    matched = False
    for row in ws.iter_rows(min_row=2):
        row_email = str(row[4].value or "").strip().lower()
        if row_email and row_email == target_email:
            row[8].value = "sent"
            row[9].value = today
            row[11].value = f"Batch 3 sent via SMTP ({MAIL_USER})"
            matched = True
            break
    if not matched:
        for row in ws.iter_rows(min_row=2):
            if str(row[1].value or "").strip().lower() == msg["site"].strip().lower():
                row[8].value = "sent"
                row[9].value = today
                row[11].value = f"Batch 3 sent via SMTP ({MAIL_USER})"
                break
    wb.save(TRACKER)


def parse_limit():
    for i, arg in enumerate(sys.argv):
        if arg == "--limit" and i + 1 < len(sys.argv):
            return int(sys.argv[i + 1])
        if arg.startswith("--limit="):
            return int(arg.split("=", 1)[1])
    return None


def main():
    send = "--send" in sys.argv
    limit = parse_limit()
    already_sent = already_sent_emails()
    pending = [m for m in OUTREACH if m["to"].strip().lower() not in already_sent]
    skipped = len(OUTREACH) - len(pending)
    batch = pending[:limit] if limit is not None else pending

    print(f"Mode: {'SEND' if send else 'DRY RUN (pass --send to dispatch)'}")
    print(f"From: {MAIL_USER} via {MAIL_HOST}:{MAIL_PORT} "
          f"({'SSL' if MAIL_USE_SSL else 'STARTTLS'})")
    print(f"Queue: {len(batch)} to process ({len(pending)} pending, {skipped} already marked sent)\n")

    sent_ok = 0
    for idx, msg in enumerate(batch, 1):
        print(f"[{idx}/{len(batch)}] {msg['site']} -> {msg['to']}")
        print(f"    Subject: {msg['subject']}")
        if not send:
            print("    [dry run] preview: " + msg["body"].splitlines()[2][:95] + "...")
            continue
        mime = render(msg)
        try:
            if MAIL_USE_SSL:
                with smtplib.SMTP_SSL(MAIL_HOST, MAIL_PORT, timeout=30) as s:
                    s.login(MAIL_USER, MAIL_PASSWORD)
                    s.sendmail(MAIL_USER, [msg["to"]], mime.as_string())
            else:
                with smtplib.SMTP(MAIL_HOST, MAIL_PORT, timeout=30) as s:
                    s.starttls()
                    s.login(MAIL_USER, MAIL_PASSWORD)
                    s.sendmail(MAIL_USER, [msg["to"]], mime.as_string())
            print("    OK - accepted by server; tracker updated")
            mark_tracker(msg)
            save_local_copy(mime, msg["site"])
            save_server_sent_copy(mime)
            sent_ok += 1
            if idx < len(batch):
                time.sleep(3)
        except smtplib.SMTPAuthenticationError:
            sys.exit("    AUTH FAILED - the mailbox password in .env (BSF_MAIL_PASS) is\n"
                     "    not current. Nothing was sent.")
        except Exception as e:
            print(f"    FAILED: {e} - NOT marked sent in the tracker")

    if send:
        print(f"\nDone: {sent_ok}/{len(batch)} accepted. Remaining pending: {len(pending) - sent_ok}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
