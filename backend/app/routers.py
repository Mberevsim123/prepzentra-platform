"""Router registry — one place listing every module's HTTP surface."""

from __future__ import annotations

from fastapi import APIRouter


def root_routers() -> list[APIRouter]:
    from app.modules.operations.router import health_router

    return [health_router]


def api_routers() -> list[APIRouter]:
    from app.modules.academic.router import router as academic_router
    from app.modules.administration.academic_router import admin_router as academic_admin
    from app.modules.administration.router import router as admin_router
    from app.modules.administration.subscription_router import router as subscription_plan_admin
    from app.modules.administration.subscription_router import subscriptions_router as subscription_admin
    from app.modules.agents.router import admin_router as agents_admin
    from app.modules.agents.router import assistant_router
    from app.modules.ai.router import admin_router as ai_admin
    from app.modules.catalogue.router import admin_router as catalogue_admin
    from app.modules.catalogue.router import router as catalogue_router
    from app.modules.commerce.router import router as commerce_router
    from app.modules.content.router import admin_router as content_admin
    from app.modules.content.router import router as content_router
    from app.modules.fulfilment.router import admin_router as fulfilment_admin
    from app.modules.fulfilment.router import router as fulfilment_router
    from app.modules.identity.google import router as google_identity_router
    from app.modules.identity.router import router as identity_router
    from app.modules.notifications.router import admin_router as notifications_admin
    from app.modules.notifications.router import router as email_webhook_router
    from app.modules.operations.router import router as operations_router
    from app.modules.payments.router import admin_router as finance_admin
    from app.modules.payments.router import router as payments_router
    from app.modules.payments.router import webhook_router
    from app.modules.practice.router import admin_router as question_report_admin
    from app.modules.practice.router import public_router as practice_catalogue
    from app.modules.practice.router import router as practice_router
    from app.modules.question_bank.router import admin_router as question_bank_admin
    from app.modules.question_generation.router import admin_router as question_generation_admin
    from app.modules.receipts.router import admin_router as receipts_admin
    from app.modules.receipts.router import router as receipts_router
    from app.modules.search.router import router as search_router
    from app.modules.subscriptions.router import router as subscription_router

    # Routes are tried in this order, so the busiest come first.
    return [
        practice_router, practice_catalogue, identity_router, google_identity_router, operations_router, catalogue_router, content_router, search_router,
        commerce_router, payments_router, receipts_router, fulfilment_router, webhook_router, email_webhook_router,
        admin_router, catalogue_admin, content_admin, finance_admin, fulfilment_admin, receipts_admin,
        notifications_admin, ai_admin, agents_admin, assistant_router, academic_router, academic_admin, subscription_plan_admin,
        question_bank_admin, question_generation_admin, subscription_admin, subscription_router,
        question_report_admin,
    ]
