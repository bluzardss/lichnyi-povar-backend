from fastapi import APIRouter, Depends, HTTPException, status, File, UploadFile, Form
from src.api.dependencies.auth import get_current_user
from src.services.llm_client import LLMClient
from typing import List, Optional
from pydantic import BaseModel
import json

router = APIRouter(prefix="/recipes", tags=["recipes"])

# Pydantic модели для запросов и ответов (внутренние - английские)
class RecipeBase(BaseModel):
    name: str
    description: Optional[str] = None
    cooking_time: int  # в минутах
    difficulty: str
    servings: int
    cuisine: str

class RecipeCreate(RecipeBase):
    ingredients: List[dict]  # список ингредиентов с деталями
    steps: List[dict]      # список шагов
    nutrition: dict        # пищевая ценность
    chef_tip: Optional[str] = None
    serving_suggestion: Optional[str] = None
    image_prompt: Optional[str] = None

class RecipeResponse(RecipeBase):
    id: int
    user_id: int
    ingredients: List[dict]
    steps: List[dict]
    nutrition: dict
    chef_tip: Optional[str] = None
    serving_suggestion: Optional[str] = None
    image_prompt: Optional[str] = None
    created_at: str

    class Config:
        orm_mode = True


def transform_recipe_to_russian(recipe: dict) -> dict:
    """Transform internal English field names to Russian for frontend."""
    return {
        "id": recipe["id"],
        "название_блюда": recipe["name"],
        "описание": recipe.get("description", ""),
        "время_готовки_минут": recipe["cooking_time"],
        "сложность": recipe["difficulty"],
        "порций": recipe["servings"],
        "кухня": recipe["cuisine"],
        "ингредиенты": [
            {
                "название": ing.get("name", ""),
                "количество": ing.get("amount", ""),
                "обязательный": ing.get("mandatory", True),
                "калории_на_100г": ing.get("calories", 0),
                "белки_на_100г": ing.get("proteins", 0),
                "жиры_на_100г": ing.get("fats", 0),
                "углеводы_на_100г": ing.get("carbs", 0),
                "калории_итого": ing.get("calories", 0),
                "белки_итого_г": ing.get("proteins", 0),
                "жиры_итого_г": ing.get("fats", 0),
                "углеводы_итого_г": ing.get("carbs", 0),
            }
            for ing in recipe.get("ingredients", [])
        ],
        "шаги": [
            {
                "номер": step.get("number", 0),
                "текст": step.get("text", ""),
                "длительность_секунд": step.get("duration_seconds", 0),
                "подсказка": step.get("hint", ""),
            }
            for step in recipe.get("steps", [])
        ],
        "пищевая_ценность": {
            "калории_всего": recipe["nutrition"].get("calories", 0) * recipe["servings"],
            "калории_на_порцию": recipe["nutrition"].get("calories", 0),
            "белки_всело_г": recipe["nutrition"].get("proteins", 0) * recipe["servings"],
            "жиры_всело_г": recipe["nutrition"].get("fats", 0) * recipe["servings"],
            "углеводы_всело_г": recipe["nutrition"].get("carbs", 0) * recipe["servings"],
            "белки_на_порцию_г": recipe["nutrition"].get("proteins", 0),
            "жиры_на_порцию_г": recipe["nutrition"].get("fats", 0),
            "углеводы_на_порцию_г": recipe["nutrition"].get("carbs", 0),
            "процент_белков": round(recipe["nutrition"].get("proteins", 0) * 4 / max(recipe["nutrition"].get("calories", 1), 1) * 100, 1),
            "процент_жиров": round(recipe["nutrition"].get("fats", 0) * 9 / max(recipe["nutrition"].get("calories", 1), 1) * 100, 1),
            "процент_углеводов": round(recipe["nutrition"].get("carbs", 0) * 4 / max(recipe["nutrition"].get("calories", 1), 1) * 100, 1),
            "теги": [],
        },
        "совет_шефа": recipe.get("chef_tip", ""),
        "рекомендация_подачи": recipe.get("serving_suggestion", ""),
        "image_prompt": recipe.get("image_prompt", ""),
    }


@router.post("/analyze-dish")
async def analyze_dish(
    text: str = Form(...),
    image: Optional[UploadFile] = File(None),
    servings: int = Form(2),
    cuisine: str = Form("Любая"),
    preferences: str = Form("Никаких"),
    current_user: dict = Depends(get_current_user)
):
    """
    Анализировать блюдо по тексту и/или фото и вернуть рецепт.
    Параметры из интервью (опционально, для Mini App используются дефолты).
    """
    # Читаем изображение если есть
    image_bytes = None
    if image:
        image_bytes = await image.read()
    
    # Вызываем реальный LLM
    llm_client = LLMClient()
    try:
        recipe = await llm_client.analyze_dish(
            text=text,
            image_bytes=image_bytes,
            servings=servings,
            cuisine=cuisine,
            preferences=preferences
        )
    except Exception as e:
        # Логируем ошибку и возвращаем 500
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"[LLM] Failed to generate recipe: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка генерации рецепта нейросетью: {str(e)}"
        )
    
    # Добавляем ID пользователя и созданное время
    recipe["user_id"] = current_user["id"]
    from datetime import datetime
    recipe["created_at"] = datetime.utcnow().isoformat() + "Z"
    
    return transform_recipe_to_russian(recipe)


@router.post("/", response_model=RecipeResponse)
async def create_recipe(
    recipe: RecipeCreate,
    current_user: dict = Depends(get_current_user)
):
    """
    Сохранить новый рецепт для пользователя.
    """
    # В реальном приложении: сохранить в базу данных и вернуть сохраненный объект
    # Здесь просто возвращаем преобразованный рецепт
    recipe_data = recipe.dict()
    recipe_data.update({
        "id": 0,  # будет присвоен БД
        "user_id": current_user["id"],
        "created_at": "2026-10-16T00:00:00Z"  # placeholder
    })
    return transform_recipe_to_russian(recipe_data)


@router.get("/")
async def get_user_recipes(
    current_user: dict = Depends(get_current_user),
    limit: int = 10,
    offset: int = 0
):
    """
    Получить список рецептов текущего пользователя с пагинацией.
    """
    # TODO: реализовать через БД
    # Пока возвращаем пустой список
    return []


@router.get("/{recipe_id}")
async def get_recipe(
    recipe_id: int,
    current_user: dict = Depends(get_current_user)
):
    """
    Получить рецепт по ID, если он принадлежит текущему пользователю.
    """
    # TODO: реализовать через БД
    raise HTTPException(status_code=404, detail="Recipe not found")


@router.delete("/{recipe_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recipe(
    recipe_id: int,
    current_user: dict = Depends(get_current_user)
):
    """
    Удалить рецепт по ID, если он принадлежит текущему пользователю.
    """
    # TODO: реализовать через БД
    raise HTTPException(status_code=404, detail="Recipe not found")
