# SUARCHE Clothing Deployment Guide

This repository is prepared for a two-project Vercel deployment:

- Frontend: repository root
- Backend: `backend/`

## 1. Deploy the backend

1. Create a new Vercel project from this GitHub repo.
2. Set the **Root Directory** to `backend`.
3. Keep the framework preset as **Other** if Vercel asks.
4. Add these environment variables in Vercel Project Settings:
   - `FLASK_ENV=production`
   - `SECRET_KEY=...`
   - `SUPABASE_URL=...`
   - `SUPABASE_ANON_KEY=...`
   - `SUPABASE_SERVICE_ROLE_KEY=...` if your routes need it
   - `CORS_ORIGINS=https://your-frontend-domain.vercel.app`
5. Deploy.

The backend entrypoint is `backend/api/index.py`, which loads the Flask app from `backend/app.py`.

## 2. Deploy the frontend

1. Create a second Vercel project from the same repository.
2. Set the **Root Directory** to the repo root.
3. Deploy the static frontend.
4. Update `deploy-config.js` so `window.APP_CONFIG.API_BASE` points at your deployed backend URL.
5. Redeploy the frontend after changing the API base.

## 3. Post-deploy checks

1. Open the frontend URL.
2. Confirm the login form sends requests to the backend production URL.
3. Confirm `POST /login` returns `200`.
4. Confirm CORS preflight `OPTIONS /login` is allowed from the frontend origin.

## 4. Local development

Backend:

```bash
cd backend
python app.py
```

Frontend:

```bash
python serve_frontend.py
```

## 5. Notes

- Keep secrets in Vercel environment variables, not in git.
- The repo already includes Vercel-compatible import fallbacks for flattened deployment bundles.