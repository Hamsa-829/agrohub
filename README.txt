AGROHUB - UPDATED PROJECT FILES

Included files:
- app.py
- models.py
- requirements.txt
- templates/page.html
- static/css/style.css

IMPORTANT DATABASE NOTE
Your existing SQLite database and the migration completed on 01-12-2026 are not included or replaced by this bundle. Keep your existing instance/agrohub.db and its backup files. Do not run the migration script again.

INSTALL / REPLACE
1. Close the Flask run process in PyCharm if it is running (Ctrl+C in the PyCharm Terminal).
2. Make a backup copy of your current project folder before replacing files.
3. Replace the project app.py and models.py with the files in this bundle.
4. Replace templates/page.html with this bundle's templates/page.html.
5. Replace static/css/style.css with this bundle's static/css/style.css.
6. Keep your existing instance folder, database, CSV price files, .venv/agro_env, and other project data.
7. Activate your existing virtual environment in PyCharm Terminal.
8. Install dependencies with: pip install -r requirements.txt
9. Start the application with: python app.py

PASSWORD RESET
This development version prints the password-reset URL in the PyCharm Terminal. The link expires after 30 minutes. Email delivery is not configured.

DATA SOURCES
Market prices are read from government_market_prices.csv and hopcoms_prices.csv in the same folder as app.py. The weather page uses Open-Meteo and needs an internet connection.

SECURITY
The built-in SECRET_KEY is for local development only. Set a long random SECRET_KEY environment variable before deploying publicly. Debug mode is enabled for local development and should be disabled for deployment.


UPDATE NOTES
- Mandi Trader now has the same buyer-only dashboard, navigation and permissions as Buyer. It cannot publish crops or process farmer booking requests.
- Added public Waste Management page at /waste-management. Guests and all account roles can list clean plant-based wet waste.
- Strict listing confirmation rejects posts unless the user confirms no plastic or other contamination.
- Waste listing table is created automatically by db.create_all(); existing user, crop and booking data is not dropped.

REFERENCE UI UPDATE
- Typography uses Aptos/Segoe UI/Arial fallbacks to closely match the supplied screenshots. The PDF contains photographs of the reference website, so its exact original web font cannot be extracted with certainty.
