"""Login Microsoft via device-code flow (MSAL) con cache token su disco.

Non richiede client secret (adatto ad app desktop/pubbliche). Al primo avvio
viene mostrato un codice da inserire su https://microsoft.com/devicelogin;
i login successivi sono silenziosi grazie alla cache locale.
"""
from __future__ import annotations

import msal

import config


def get_access_token() -> str:
    if not config.AZURE_CLIENT_ID:
        raise RuntimeError(
            "AZURE_CLIENT_ID non configurato in .env. Vedi README.md per la registrazione "
            "dell'app su Azure Portal."
        )

    cache = msal.SerializableTokenCache()
    if config.TOKEN_CACHE_PATH.exists():
        cache.deserialize(config.TOKEN_CACHE_PATH.read_text(encoding="utf-8"))

    app = msal.PublicClientApplication(
        config.AZURE_CLIENT_ID,
        authority=config.GRAPH_AUTHORITY,
        token_cache=cache,
    )

    result = None
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(config.GRAPH_SCOPES, account=accounts[0])

    if not result:
        flow = app.initiate_device_flow(scopes=config.GRAPH_SCOPES)
        if "user_code" not in flow:
            raise RuntimeError(f"Impossibile avviare il login Microsoft: {flow}")
        print(flow["message"])
        result = app.acquire_token_by_device_flow(flow)

    if cache.has_state_changed:
        config.TOKEN_CACHE_PATH.write_text(cache.serialize(), encoding="utf-8")

    if not result or "access_token" not in result:
        error = (result or {}).get("error_description", "risposta vuota da Microsoft")
        raise RuntimeError(f"Login Microsoft fallito: {error}")

    return result["access_token"]
