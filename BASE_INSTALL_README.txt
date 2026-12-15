AGROHUB + AGROWASTE UPDATE BUNDLE
=================================

WHAT THIS UPDATE ADDS
- Adds Community / Public User as a separate account role using the existing User table.
- Community users can register, sign in, browse the AgroWaste marketplace, publish listings, add materials to cart, send collection requests, and track orders.
- Expands waste categories to include organic, vegetable, fruit, crop residues, dry leaves, rice husk and straw, plus recyclable categories.
- Adds a multi-item session cart, quantity checks, receiving location, collection preference, order records and supplier/customer order views.
- Adds order status actions: Accepted, Rejected, Collection Scheduled, Ready for Collection and Completed.
- Restores available listing quantity when a supplier rejects an order item.
- Fixes invalid Jinja number formatting in waste_marketplace.html.
- Adds new database tables WasteOrder and WasteOrderItem. Existing tables and crop data are not intentionally modified.
- Preserves existing crop, booking, price intelligence, weather and account functionality by starting from the supplied project files.

FILES IN THIS BUNDLE
- app.py: Flask routes, login/register role support, marketplace and checkout logic.
- models.py: existing database models plus new order models.
- templates/page.html: existing AgroHub pages with Community dashboard and waste navigation.
- templates/waste_marketplace.html: waste browsing, posting, listing and request screens.
- templates/waste_cart.html: cart.
- templates/waste_checkout.html: receiving location and collection request.
- templates/waste_orders.html: customer and supplier order tracking.
- templates/waste_management.html: preserved legacy wet-waste page.
- static/css/style.css and static/css/waste.css: existing visual styles.

INSTALLATION (WINDOWS / VS CODE OR PYCHARM)
1. Close the running Flask server with Ctrl+C.
2. Make a backup copy of your complete AgroHub project folder. Do not delete or replace your SQLite database.
3. Extract this ZIP to a temporary folder.
4. Copy the included app.py and models.py into your project root, replacing those two files.
5. Copy the included templates folder into your project, choosing Merge/Replace when Windows asks. Do not delete other templates.
6. Copy the included static folder into your project, choosing Merge/Replace. Do not delete other static assets.
7. Activate your existing virtual environment in the VS Code terminal. Example: .\agro_env\Scripts\Activate.ps1
   If your environment folder has another name, activate that existing environment instead.
8. Install dependencies only if needed: pip install -r requirements.txt
9. Start the app: python app.py
10. Open http://127.0.0.1:5000

DATABASE SAFETY
The application calls db.create_all() at startup. This creates the two new waste-order tables if they do not exist. It does not add columns to or intentionally drop existing tables. Keep your database backup. Do not run the old migration script again.

TEST CHECKLIST
- Sign in using each existing role and confirm the old dashboard still opens.
- Register a new Community / Public User account and sign in.
- As Farmer, Buyer, Mandi Trader or Community user, publish a waste listing.
- Sign in as another account, browse, add one or more listings to cart, remove an item, and place a collection request.
- Sign in as the supplier and update the order item status.
- Verify that rejected items return their quantity to the listing.
- Test crop listing, crop booking, price intelligence and weather pages.

IMPORTANT SCOPE NOTES
This is a working integration foundation, not yet every advanced item in the full product vision. The current listing form accepts one public image URL rather than multiple uploaded photos. Search/filter is basic; there is no live map, location autocomplete, notification history for waste orders, payment gateway, automated transport assignment, QR scanning, or admin verification panel in this bundle. Delivery is not promised: the workflow is a collection request that suppliers must coordinate. These should be implemented and tested as later phases rather than represented as already complete.
