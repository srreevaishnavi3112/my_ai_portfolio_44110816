"""Generate the synthetic sample dataset data/bug_reports.csv.

All data is fabricated - no real personal or confidential information.
Run:  python scripts/generate_dataset.py
"""
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

SEED = 42
LEVELS = ["Low", "Medium", "High", "Critical"]

# (module, reporter severity, steps, [title variants])
# More than one title variant = the same underlying bug reported several times.
BUGS = [
    # ---------------- Login ----------------
    ("Login", "High", "1. Open login page 2. Enter valid email and password 3. Click Login 4. Error 'Invalid credentials' is shown",
     ["Unable to login with valid credentials", "Login fails even with correct username and password", "Cannot log in using valid credentials"]),
    ("Login", "Medium", "1. Click Forgot password 2. Enter registered email 3. Submit 4. Wait 15 minutes, no email arrives",
     ["Password reset email not received", "Reset password email never arrives", "Password reset mail not received after request"]),
    ("Login", "High", "1. Log in successfully 2. Wait a few seconds 3. App redirects back to login page",
     ["Session expires immediately after login", "User is logged out right after signing in", "Session ends a few seconds after successful login"]),
    ("Login", "Low", "1. Open login page on a 360px wide phone 2. Observe the Login button",
     ["Login button misaligned on small screens", "Login button is misaligned on mobile screens"]),
    ("Login", "High", "1. Enter a wrong password once 2. Try again with the right password 3. Account shows as locked",
     ["Account locked after one failed attempt", "Account gets locked after a single wrong password"]),
    ("Login", "Critical", "1. Enter an email containing an apostrophe, e.g. o'neil@test.com 2. Click Login 3. Raw SQL error appears",
     ["SQL error shown when email contains apostrophe"]),
    ("Login", "Medium", "1. Tick Remember me 2. Log in 3. Close and reopen the browser 4. User is asked to log in again",
     ["Remember me checkbox does not persist session"]),
    ("Login", "High", "1. Fill the login form 2. Click Submit 3. The page crashes with a white screen",
     ["Page crashes on submit"]),
    # ---------------- Cart ----------------
    ("Cart", "High", "1. Open any product 2. Click Add to Cart 3. Cart counter stays at 0",
     ["Cannot add item to cart", "Add to cart button does not add the item", "Item is not added to cart when clicking Add to Cart"]),
    ("Cart", "Medium", "1. Add an item 2. Change quantity from 1 to 3 in cart 3. Total still shows the price of 1",
     ["Cart total not updated after changing quantity", "Cart total does not update when quantity is changed", "Quantity change does not refresh cart total"]),
    ("Cart", "High", "1. Add items to cart 2. Log out 3. Log in again 4. Cart is empty",
     ["Cart items disappear after logout", "Cart is emptied after user logs out and logs in again"]),
    ("Cart", "Low", "1. Click the remove icon on a cart item 2. Read the confirmation popup text 3. 'Are you shure' is spelled wrongly",
     ["Typo in remove item confirmation message", "Spelling mistake in remove from cart confirmation popup"]),
    ("Cart", "Medium", "1. Add an item 2. Open cart 3. Click the Remove button 4. Nothing happens",
     ["Cannot remove item from cart", "Remove button in cart does nothing"]),
    ("Cart", "Medium", "1. Add an item 2. Enter coupon SAVE10 in cart 3. Click Apply 4. Discount is not applied",
     ["Coupon code not applied"]),
    ("Cart", "Medium", "1. Open cart with 5 items 2. Click the Save for later button 3. Nothing happens",
     ["Button not responding"]),
    ("Cart", "Low", "1. Add 50 items to cart 2. Open cart page 3. Page takes about 8 seconds to load",
     ["Cart page loads slowly"]),
    # ---------------- Payments ----------------
    ("Payments", "Critical", "1. Place an order 2. Pay by card 3. Payment succeeds 4. Bank statement shows two debits",
     ["Double charge on successful payment", "Customer charged twice for single order", "Payment amount deducted twice for one transaction"]),
    ("Payments", "High", "1. Go to checkout 2. Enter valid card details 3. Click Pay 4. Payment declined error",
     ["Payment fails with valid credit card", "Valid credit card payment gets declined", "Card payment fails even though card details are valid"]),
    ("Payments", "High", "1. Choose UPI at checkout 2. Approve in the UPI app 3. Page keeps spinning on 'Processing'",
     ["UPI payment stuck on processing screen", "UPI payment hangs on processing page"]),
    ("Payments", "Medium", "1. Complete a payment 2. Click Download receipt 3. File is empty or download fails",
     ["Payment receipt PDF not downloadable", "Cannot download payment receipt as PDF"]),
    ("Payments", "Medium", "1. Add an item 2. Enter coupon SAVE10 on payment page 3. Click Apply 4. Discount is not applied",
     ["Coupon code not applied"]),
    ("Payments", "Critical", "1. Enter payment details 2. Click Submit 3. The page crashes",
     ["Page crashes on submit"]),
    ("Payments", "High", "1. Request a refund of Rs. 500 2. Open refund status 3. It shows Rs. 50",
     ["Refund status shows wrong amount"]),
    ("Payments", "Low", "1. Open the payment page 2. Amounts are shown without the rupee symbol",
     ["Currency symbol missing on payment page"]),
    # ---------------- Search ----------------
    ("Search", "Medium", "1. Type 'laptop' in the search bar 2. Press Enter 3. 'No results found' is shown although laptops exist",
     ["Search returns no results for valid keyword", "Search results are empty for an existing product name", "No results shown when searching a valid keyword"]),
    ("Search", "Low", "1. Type 2 letters in the search bar 2. The suggestions dropdown overlaps the page footer",
     ["Search suggestions dropdown overlaps footer", "Autocomplete dropdown overlaps the footer"]),
    ("Search", "High", "1. Apply 4 filters 2. Click Search 3. Results appear after more than 20 seconds",
     ["Search is very slow with more than 3 filters", "Search takes over 20 seconds when multiple filters applied"]),
    ("Search", "Medium", "1. Open the search page 2. Submit a search 3. The page stays blank after loading",
     ["Page shows blank screen after loading"]),
    ("Search", "Low", "1. Search for 'Phone' 2. Search for 'phone' 3. Results differ",
     ["Search is case sensitive"]),
    ("Search", "Medium", "1. Set price filter 100 to 500 2. Results include items priced 900",
     ["Filter by price range ignores upper limit"]),
    # ---------------- Profile ----------------
    ("Profile", "Medium", "1. Open Profile 2. Upload a .png photo 3. Error 'Upload failed' appears",
     ["Profile photo upload fails for PNG files", "Cannot upload PNG as profile picture", "PNG profile image upload shows error"]),
    ("Profile", "Medium", "1. Open Profile 2. Upload a .jpg photo 3. Error 'Upload failed' appears",
     ["Profile photo upload fails for JPG files"]),
    ("Profile", "Low", "1. Set a long user name 2. Look at the header 3. The name is cut off",
     ["Profile name truncated in header", "Long user name gets cut off in header"]),
    ("Profile", "High", "1. Edit the profile address 2. Click Save 3. Reload and the old address is back",
     ["Changes to profile not saved", "Profile edits are lost after clicking Save"]),
    ("Profile", "High", "1. Edit the profile 2. Click Submit 3. The page crashes",
     ["Page crashes on submit"]),
    ("Profile", "Low", "1. Open Profile 2. Type letters in the phone number field 3. Field accepts them",
     ["Phone number accepts letters"]),
    # ---------------- Notifications ----------------
    ("Notifications", "High", "1. Trigger an order update 2. Wait for the push notification 3. It arrives about 10 minutes late",
     ["Push notification delayed by 10 minutes", "Push notifications arrive very late", "Delay of around 10 minutes in receiving push notifications"]),
    ("Notifications", "High", "1. Place an order 2. Wait for the confirmation email 3. No email is ever received",
     ["Email notification not sent for order confirmation"]),
    ("Notifications", "Medium", "1. Trigger a notification email 2. Check the inbox 3. Email is in the spam folder",
     ["Email notification goes to spam folder", "Notification emails land in spam", "System emails are delivered to spam"]),
    ("Notifications", "Low", "1. Receive 3 notifications 2. Read them all 3. Badge still shows 3",
     ["Notification badge count wrong", "Unread notification badge shows incorrect count"]),
    ("Notifications", "Medium", "1. Open notification centre 2. Click Mark all as read 3. Nothing changes",
     ["Cannot mark all notifications as read", "Mark all as read button has no effect"]),
    ("Notifications", "Low", "1. Receive a notification 2. The sound plays twice",
     ["Notification sound plays twice"]),
    # ---------------- Orders ----------------
    ("Orders", "High", "1. Place an order 2. Wait 3 days 3. Status is still 'Processing'",
     ["Order status stuck on Processing", "Order status never changes from Processing", "Order remains in Processing state forever"]),
    ("Orders", "Medium", "1. Open an order 2. Check the delivery address 3. It shows the address of an older order",
     ["Wrong delivery address shown in order details", "Order details display incorrect delivery address"]),
    ("Orders", "Medium", "1. Open Order history with 40 orders 2. Go from page 2 to page 4 3. Page 3 is skipped",
     ["Order history pagination skips page 3", "Page 3 missing in order history pagination"]),
    ("Orders", "Medium", "1. Open a delivered order 2. Click Download invoice 3. Server returns 404",
     ["Cannot download invoice", "Invoice download link returns 404", "Invoice PDF link gives Not Found error"]),
    ("Orders", "High", "1. Open My Orders 2. The page remains blank after loading",
     ["Page shows blank screen after loading"]),
    ("Orders", "Medium", "1. Order an item 2. After it ships, open the order 3. Cancel button is still visible",
     ["Cancel order button visible after shipping"]),
    ("Orders", "High", "1. Place two orders in the same second 2. Both invoices carry the same invoice number",
     ["Invoice number duplicated across orders"]),
    ("Orders", "Low", "1. Open an order 2. Delivery date is shown as 2026-12-05T00:00:00Z",
     ["Delivery date shows in wrong format"]),
    # ---------------- Settings ----------------
    ("Settings", "Medium", "1. Switch on dark mode 2. Refresh the page 3. Light mode is back",
     ["Dark mode not saved after refresh", "Dark mode setting resets on page reload", "Theme preference not persisted after refresh"]),
    ("Settings", "Low", "1. Open the language dropdown 2. English and Hindi are listed twice",
     ["Language dropdown shows duplicate entries", "Duplicate languages listed in language dropdown"]),
    ("Settings", "High", "1. Open Change password 2. Submit old and new password 3. Server error 500",
     ["Cannot change account password", "Change password form returns server error"]),
    ("Settings", "Medium", "1. Change the account email 2. Click the confirmation link 3. Link says it has expired",
     ["Email change confirmation link expired", "Confirmation link for email change shows expired message"]),
    ("Settings", "Medium", "1. Open Settings 2. Click the Export data button 3. Nothing happens",
     ["Button not responding"]),
    ("Settings", "High", "1. Click Delete account 2. Account is deleted instantly without any prompt",
     ["Delete account has no confirmation"]),
    ("Settings", "Low", "1. Change timezone 2. Save 3. Reopen Settings and the timezone is reset",
     ["Timezone not saved"]),
]

NO_STEPS_TITLES = {"Delivery date shows in wrong format", "Order remains in Processing state forever"}
EXTRA = ["", " Happens every time.", " Seen on Chrome 120.", " Reproduced on the Android app.", " Also on Firefox."]


def main():
    rng = random.Random(SEED)
    rows = []
    start = date(2026, 9, 1)
    for module, sev, steps, titles in BUGS:
        base = start + timedelta(days=rng.randint(0, 80))
        for i, title in enumerate(titles):
            s = LEVELS.index(sev)
            if i > 0 and rng.random() < 0.35:  # reporters disagree sometimes
                s = max(0, min(3, s + rng.choice([-1, 1])))
            st = "" if title in NO_STEPS_TITLES else steps + (rng.choice(EXTRA) if i > 0 else "")
            rows.append({
                "module": module,
                "reported_on": (base + timedelta(days=0 if i == 0 else rng.randint(1, 20))).isoformat(),
                "title": title,
                "steps": st,
                "reporter_severity": LEVELS[s],
            })
    rows.sort(key=lambda r: (r["reported_on"], rng.random()))
    df = pd.DataFrame(rows)
    df.insert(0, "bug_id", [f"BUG-{i:04d}" for i in range(1, len(df) + 1)])
    out = Path(__file__).resolve().parent.parent / "data" / "bug_reports.csv"
    df.to_csv(out, index=False)
    print(f"Wrote {len(df)} rows to {out}")


if __name__ == "__main__":
    main()
