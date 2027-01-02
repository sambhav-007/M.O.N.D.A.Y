# M.O.N.D.A.Y. — Google Contacts and Gmail Drafts OAuth2 Setup

This guide covers Google OAuth for live contact lookup and optional Gmail API draft creation. It is not required for opening a pre-filled Gmail composer in the user's signed-in default browser. Browser composition is used by the step-by-step compose flow; it does not send an email.

---

## 1. Direct Answers to Architecture Questions

### Q1: Do I need a Google Cloud Project & Client ID?
Only for Google API features, such as Gmail API draft creation and Google contact lookup. Browser composition does not use this API credential.

### Q2: Will a browser consent screen pop up asking me to log in and approve access?
**Yes.** On the first Google API use, M.O.N.D.A.Y. invokes Google's `InstalledAppFlow` and asks you to grant the requested scopes.

### Q3: Where and how is the auth token stored?
The refresh token is saved locally at `data/google_token.json`; the OAuth client file belongs at `data/credentials.json`.

---

## 2. Setup Instructions (5 Minutes)

1. **Go to Google Cloud Console**:
   Open [https://console.cloud.google.com/apis/credentials](https://console.cloud.google.com/apis/credentials)

2. **Enable Google APIs**:
   - In **APIs & Services → Library**, enable **Google People API** for contact lookup.
   - Enable **Gmail API** if you want M.O.N.D.A.Y. to create real Gmail drafts.

3. **Create OAuth Client ID**:
   - Go to **Credentials** $\rightarrow$ Click **Create Credentials** $\rightarrow$ Select **OAuth client ID**.
   - Application type: **Desktop App**.
   - Name: `M.O.N.D.A.Y. Desktop Assistant`.
   - Click **Create**.

4. **Download `credentials.json`**:
   - Click **Download JSON**.
   - Save it to `data/credentials.json` in the project directory.

5. **Authenticate for API drafts**:
   - Install the integration dependencies with `pip install -e ".[integrations]"`.
   - Add `MONDAY_GMAIL_DRAFTS=on` to the project `.env` file (or set it in the process environment) before starting M.O.N.D.A.Y. This enables API-created Gmail drafts for flows that use the API.
   - Run an explicit draft command. On first Google API use, a browser opens for OAuth consent; the token is then stored in `data/google_token.json`.

API draft creation requires private mode to be off for that request. The browser compose flow also requires private mode to be off and opens the default browser's existing profile; sign in to the intended Gmail account there first. It saves a local recovery copy, opens the pre-filled composer, and never sends. If the browser cannot be opened, MONDAY reports the failure and preserves the local copy. Sending from MONDAY remains a separate confirmed action.
