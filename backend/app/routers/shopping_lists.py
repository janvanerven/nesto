from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.database import get_db
from app.schemas.shopping_list import (
    BulkItemsCreate,
    RecipeExtractRequest,
    RecipeExtractResponse,
    RecipeResponse,
    ShoppingItemCreate,
    ShoppingItemResponse,
    ShoppingItemUpdate,
    ShoppingListCreate,
    ShoppingListResponse,
    ShoppingListUpdate,
    SuggestionResponse,
)
from app.services.ai import rate_limit, recipe_extract, settings_service
from app import token_auth
from app.services import previews
from app.services.asked import Asked, carry_out, new_id_of, take
from app.services.household_service import get_household
from app.services.safe_fetch import FetchError, safe_fetch_html
from app.services import list_suggestion_service, shopping_list_service as svc

router = APIRouter(prefix="/api/households/{household_id}/lists", tags=["lists"])


# --- List endpoints ---

@router.get("", response_model=list[ShoppingListResponse])
async def get_lists(
    household_id: str,
    status: str | None = Query(None),
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await svc.list_shopping_lists(db, household_id, status=status)


@router.post("", response_model=ShoppingListResponse, status_code=201)
async def create_list(
    household_id: str,
    body: ShoppingListCreate,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    asked: Asked = Depends(take),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    if asked.by_item:
        new_id = new_id_of(asked, body.id)
        return await carry_out(
            db, request, user_id, asked, "add_list", {"household": household_id},
            see=lambda: previews.new_list(db, household_id, body, new_id),
            run=lambda _ids: svc.create_shopping_list(db, household_id, user_id, body),
        )
    return await svc.create_shopping_list(db, household_id, user_id, body)


@router.patch("/{list_id}", response_model=ShoppingListResponse)
async def update_list(
    household_id: str,
    list_id: str,
    body: ShoppingListUpdate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await svc.update_shopping_list(db, list_id, household_id, body)


@router.delete("/{list_id}", status_code=204)
async def delete_list(
    household_id: str,
    list_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    await svc.delete_shopping_list(db, list_id, household_id)


@router.post("/{list_id}/complete", response_model=ShoppingListResponse)
async def complete_list(
    household_id: str,
    list_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await svc.complete_shopping_list(db, list_id, household_id)


@router.get("/{list_id}/suggestions", response_model=SuggestionResponse)
async def get_suggestions(
    household_id: str,
    list_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    shopping_list = await svc._get_list_or_404(db, list_id, household_id)
    if shopping_list.kind != "groceries":
        raise HTTPException(status_code=400, detail="Suggestions are only available for grocery lists")
    return await list_suggestion_service.suggest_items(db, household_id, list_id)


@router.post("/{list_id}/recipes/extract", response_model=RecipeExtractResponse)
async def extract_recipe(
    household_id: str,
    list_id: str,
    body: RecipeExtractRequest,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    shopping_list = await svc._get_list_or_404(db, list_id, household_id)
    if shopping_list.kind != "groceries":
        raise HTTPException(status_code=400, detail="Recipes can only be added to grocery lists")
    if shopping_list.status != "active":
        raise HTTPException(status_code=409, detail="List is archived")
    api_key, model = await settings_service.get_key_and_model(db, household_id)
    rate_limit.check_and_count(household_id, user_id)
    try:
        _, html = await safe_fetch_html(body.url)
    except FetchError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    title, ingredients = await recipe_extract.extract_recipe(body.url, html, api_key, model)
    if not ingredients:
        raise HTTPException(status_code=422, detail="Couldn't find ingredients on that page")
    return RecipeExtractResponse(url=body.url, title=title, ingredients=ingredients)


# --- Item endpoints ---

@router.get("/{list_id}/items", response_model=list[ShoppingItemResponse])
async def get_items(
    household_id: str,
    list_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await svc.list_items(db, list_id, household_id)


@router.post("/{list_id}/items", response_model=ShoppingItemResponse, status_code=201)
async def create_item(
    household_id: str,
    list_id: str,
    body: ShoppingItemCreate,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    asked: Asked = Depends(take),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    if asked.by_item:
        new_id = new_id_of(asked, body.id)
        return await carry_out(
            db, request, user_id, asked, "add_list_item", {"household": household_id, "list": list_id},
            see=lambda: previews.list_items(db, household_id, list_id, [(new_id, body)]),
            run=lambda _ids: svc.create_item(db, list_id, household_id, body, user_id=user_id),
        )
    return await svc.create_item(db, list_id, household_id, body, user_id=user_id)


@router.patch("/{list_id}/items/{item_id}", response_model=ShoppingItemResponse)
async def update_item(
    household_id: str,
    list_id: str,
    item_id: str,
    body: ShoppingItemUpdate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await svc.update_item(db, item_id, list_id, household_id, body)


@router.delete("/{list_id}/items/{item_id}", status_code=204)
async def delete_item(
    household_id: str,
    list_id: str,
    item_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    await svc.delete_item(db, item_id, list_id, household_id)


@router.post("/{list_id}/items/bulk", response_model=list[ShoppingItemResponse], status_code=201)
async def create_items_bulk(
    household_id: str,
    list_id: str,
    body: BulkItemsCreate,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    asked: Asked = Depends(take),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    if body.recipe and token_auth.via_token(request):
        # A recipe is a link the household opens: only someone signed in puts one there
        raise HTTPException(status_code=403, detail="An access token adds items without a recipe")
    if asked.by_item:
        wanted = [(new_id_of(asked, item.id), item) for item in body.items]
        return await carry_out(
            db, request, user_id, asked, "add_list_items", {"household": household_id, "list": list_id},
            see=lambda: previews.list_items(db, household_id, list_id, wanted),
            # All of them or none: one transaction
            run=lambda ids: svc.create_items_bulk(
                db, list_id, household_id, user_id,
                BulkItemsCreate(items=[item for item in body.items if item.id in ids], recipe=body.recipe),
                keep_ids=True),
        )
    return await svc.create_items_bulk(db, list_id, household_id, user_id, body)


# --- Recipe endpoints ---

@router.get("/{list_id}/recipes", response_model=list[RecipeResponse])
async def get_recipes(
    household_id: str,
    list_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await svc.list_recipes(db, list_id, household_id)


@router.delete("/{list_id}/recipes/{recipe_id}", status_code=204)
async def delete_recipe(
    household_id: str,
    list_id: str,
    recipe_id: str,
    remove_items: bool = Query(False),
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    await svc.delete_recipe(db, list_id, household_id, recipe_id, remove_items)
