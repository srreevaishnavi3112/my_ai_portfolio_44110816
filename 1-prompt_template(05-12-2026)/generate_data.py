"""Generate a synthetic bug_reports.csv (100+ rows) for the Bug Report Deduplicator.

All data is synthetic - no real people, companies or confidential data.
Also writes data/bug_reports_answer_key.csv (the true group of every report),
which is ONLY used for testing duplicate precision/recall, never by the app.

Run:  python generate_data.py
"""
import csv
import os
import random
from datetime import date, timedelta

random.seed(42)
os.makedirs("data", exist_ok=True)

SEVERITIES = ["Low", "Medium", "High", "Critical"]

# module -> list of (title variants, steps, base severity)
BUGS = {
    "Login": [
        (["Login fails with correct password", "Cannot sign in even with valid credentials", "Valid password rejected on login screen"],
         "Open login page > Enter valid email and password > Click Sign In > Error 'Invalid credentials' appears", "High"),
        (["Password reset email never arrives", "Reset password mail not received", "No email received after clicking Forgot Password"],
         "Open login page > Click Forgot Password > Enter registered email > Wait 15 minutes > No email in inbox or spam", "Medium"),
        (["Login button misaligned on mobile screen", "Sign In button is shifted left on phones", "Login button not centered on small devices"],
         "Open login page on a 360px wide phone > Observe Sign In button position", "Low"),
        (["Login button disabled on mobile after typing password", "Sign In button stays greyed out on phone after entering password", "Cannot tap Login on mobile, button stays disabled"],
         "Open login page on phone > Type email and password > Sign In button remains disabled", "Medium"),
        (["Session expires immediately after login", "User logged out right after signing in", "Auto logout within seconds of successful login"],
         "Log in with valid credentials > Land on dashboard > Refresh the page > Redirected back to login", "High"),
    ],
    "Cart": [
        (["Cart total does not update after removing item", "Removing an item leaves the old cart total", "Cart price still shows removed product amount"],
         "Add two products to cart > Remove one product > Cart total still shows the price of both", "High"),
        (["Item quantity resets to 1 on page refresh", "Cart quantity goes back to one after reload", "Refreshing the cart page resets product quantity"],
         "Add product with quantity 3 > Refresh the cart page > Quantity shows 1", "Medium"),
        (["Cart icon badge shows wrong item count", "Cart badge number does not match items in cart", "Wrong number displayed on cart icon"],
         "Add 2 items > Look at the cart icon in the header > Badge shows 3", "Low"),
        (["Discount coupon can be applied multiple times", "Same coupon code accepted twice on one cart", "Coupon applied repeatedly reduces price below zero"],
         "Add product > Apply coupon SAVE10 > Apply SAVE10 again > Discount is applied twice", "High"),
        (["Cart empties after login", "Items disappear from cart when user signs in", "Guest cart lost after logging in"],
         "Add items as guest > Click Login > Sign in > Cart is empty", "Medium"),
    ],
    "Payments": [
        (["Payment page crashes on card submit", "App crashes when pressing Pay with card", "Card payment screen closes unexpectedly on submit"],
         "Add product > Go to Payment > Enter valid card details > Tap Pay > App crashes", "Critical"),
        (["Customer charged twice for single order", "Double charge on one purchase", "Card debited two times for the same order"],
         "Place order > Pay with card > Check bank statement > Two debits for the same order", "Critical"),
        (["Payment success page shows wrong amount", "Order confirmation displays incorrect total", "Wrong amount on payment confirmation screen"],
         "Complete a payment of 500 > Observe success page > Amount shows 50", "High"),
        (["UPI payment stuck on loading spinner", "UPI checkout never finishes, spinner keeps rotating", "Loading spinner forever on UPI payment"],
         "Select UPI at checkout > Approve in UPI app > Return to app > Spinner never stops", "High"),
        (["Saved card expiry date shown in wrong format", "Expiry date displayed as YYYY/MM instead of MM/YY", "Card expiry format incorrect in saved cards list"],
         "Open Saved Cards > Look at expiry date of any card > Format is YYYY/MM", "Low"),
    ],
    "Search": [
        (["Search returns no results for valid product names", "Searching an existing product shows nothing found", "Valid product keyword gives empty search results"],
         "Open search > Type 'wireless mouse' > Press Enter > 'No results found' is shown", "High"),
        (["Search suggestions dropdown overlaps footer", "Autocomplete list covers the footer links", "Suggestion box overlaps page footer"],
         "Type 'sh' in the search bar > Scroll down > Dropdown overlaps footer area", "Low"),
        (["Search filters reset when sorting results", "Applied filters cleared after changing sort order", "Changing sort removes all selected filters"],
         "Search for shoes > Apply size filter > Change sort to Price low to high > Filters are cleared", "Medium"),
        (["Search is slow with long keywords", "Long search queries take more than 10 seconds", "Slow response when searching long phrases"],
         "Type a 10-word query > Press Enter > Results appear after 12 seconds", "Medium"),
        (["Search ignores category filter", "Category filter has no effect on search results", "Results show all categories despite filter selected"],
         "Search 'charger' > Select category Electronics > Results still include Clothing", "Medium"),
    ],
    "Profile": [
        (["Profile picture upload fails for PNG files", "Cannot upload PNG as avatar", "PNG avatar upload gives generic error"],
         "Open Profile > Click Change Photo > Select a PNG file > Error 'Upload failed'", "Medium"),
        (["Changes to phone number are not saved", "Updated phone number reverts after saving", "Phone number edit does not persist"],
         "Open Profile > Edit phone number > Click Save > Reopen profile > Old number is shown", "High"),
        (["Profile page shows another user's name", "Wrong user name displayed on my profile", "Profile header displays a different account name"],
         "Log in as user A > Open Profile > Header shows the name of user B", "Critical"),
        (["Date of birth field accepts future dates", "Can enter a future date of birth", "No validation on date of birth for future dates"],
         "Open Profile > Enter a date of birth in 2035 > Click Save > Saved without error", "Low"),
        (["Typo in Preferences label on profile page", "Preferences is misspelled on profile screen", "Spelling mistake in profile settings heading"],
         "Open Profile > Look at the Preferences section heading > Word is spelled 'Prefrences'", "Low"),
    ],
    "Notifications": [
        (["Push notifications not received on Android", "Android devices get no push alerts", "No push notification appears on Android phones"],
         "Install app on Android > Enable notifications > Trigger an order update > No push notification arrives", "High"),
        (["Notification badge count never clears", "Unread badge stays after reading all notifications", "Badge number remains after opening notifications"],
         "Open Notifications > Read all messages > Go back > Badge still shows unread count", "Medium"),
        (["Duplicate email notifications for each order", "Two identical order emails received", "Order confirmation email sent twice"],
         "Place an order > Check inbox > Two identical confirmation emails arrive", "Medium"),
        (["Notification settings toggle does not persist", "Toggle resets after leaving notification settings", "Notification preference switch goes back to default"],
         "Open Notification Settings > Turn off Promotions > Leave page > Return > Toggle is on again", "Medium"),
        (["Notification sound plays in silent mode", "App makes sound even when phone is muted", "Alert tone not respecting mute mode"],
         "Put phone in silent mode > Trigger a notification > Sound plays", "Low"),
    ],
}

COUNTS = [4, 3, 4, 3, 5, 2]  # how many reports each bug gets (cycled)


def shift_severity(base: str) -> str:
    i = SEVERITIES.index(base)
    i = max(0, min(3, i + random.choice([-1, 0, 0, 0, 1])))
    return SEVERITIES[i]


def vary_steps(steps: str) -> str:
    parts = steps.split(" > ")
    style = random.choice(["full", "full", "short", "prefix"])
    if style == "short" and len(parts) > 3:
        parts = parts[:-1]
    text = " > ".join(parts)
    return ("Steps: " + text) if style == "prefix" else text


rows, key = [], []
start = date(2026, 6, 1)
n = 0
bug_no = 0
for module, bugs in BUGS.items():
    for titles, steps, sev in bugs:
        bug_no += 1
        group = f"G{bug_no:03d}"
        count = COUNTS[(bug_no - 1) % len(COUNTS)]
        picked = [titles[i % len(titles)] for i in range(count)]
        for title in picked:
            n += 1
            rows.append({
                "bug_id": f"BUG{n:04d}", "module": module,
                "reported_on": (start + timedelta(days=random.randint(0, 150))).isoformat(),
                "title": title, "steps": vary_steps(steps),
                "reporter_severity": shift_severity(sev)})
            key.append((f"BUG{n:04d}", module, group))

# ---- Edge cases -----------------------------------------------------------
# 1) IDENTICAL titles in DIFFERENT modules (must never be duplicates)
for module, steps in [
    ("Login", "Open login page > Click Sign In with empty fields > App crashes"),
    ("Payments", "Open payment page > Click Pay with empty card number > App crashes"),
    ("Cart", "Open cart > Click Checkout with an empty cart > App crashes"),
]:
    n += 1
    bug_no += 1
    rows.append({"bug_id": f"BUG{n:04d}", "module": module, "reported_on": "2026-09-15",
                 "title": "App crashes on submit", "steps": steps, "reporter_severity": "High"})
    key.append((f"BUG{n:04d}", module, f"G{bug_no:03d}"))

# 2) Bugs with NO steps (one is a true duplicate of an existing bug, one stands alone)
n += 1
rows.append({"bug_id": f"BUG{n:04d}", "module": "Login", "reported_on": "2026-10-01",
             "title": "Login fails with correct password", "steps": "", "reporter_severity": "Medium"})
key.append((f"BUG{n:04d}", "Login", key[0][2]))
n += 1
bug_no += 1
rows.append({"bug_id": f"BUG{n:04d}", "module": "Search", "reported_on": "2026-10-02",
             "title": "Search page looks weird", "steps": "", "reporter_severity": "Low"})
key.append((f"BUG{n:04d}", "Search", f"G{bug_no:03d}"))

random.shuffle(rows)  # real exports are not grouped
rows.sort(key=lambda r: r["bug_id"])  # keep IDs ordered

assert len(rows) >= 100, "Dataset must have at least 100 rows"
assert len({r["bug_id"] for r in rows}) == len(rows), "bug_id must be unique"

with open("data/bug_reports.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["bug_id", "module", "reported_on", "title", "steps", "reporter_severity"])
    w.writeheader()
    w.writerows(rows)

with open("data/bug_reports_answer_key.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["bug_id", "module", "true_group"])
    w.writerows(key)

print(f"Success! Created {len(rows)} synthetic bug reports in data/bug_reports.csv "
      f"({bug_no} real distinct bugs in the answer key)")
