from pathlib import Path

from django.contrib.admin.utils import NestedObjects
from django.db import router, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import HasPerm, SectionPermission, can_see_costs
from inventory.services import recompute_costs
from menu.models import (
    Ingredient,
    IngredientCategory,
    ModifierGroup,
    SemiProduct,
    SemiProductCategory,
    SemiProductImage,
    TechCard,
    TechCardCategory,
    TechCardDraft,
    TechCardImage,
)
from menu.clone import CloneNameSerializer, clone_semi_product, clone_tech_card
from menu.recipes import missing_modifier_compositions, recipe_query_cache, tech_card_cost
from menu.tech_card_import.recognize import recognize_tech_card
from menu.serializers import (
    AssignIngredientCategorySerializer,
    AssignSemiProductCategorySerializer,
    SetIngredientInventoryBlankSerializer,
    AssignTechCardCategorySerializer,
    IngredientCategorySerializer,
    IngredientSerializer,
    MissingModifierLineSerializer,
    MenuImageUploadSerializer,
    ModifierGroupSerializer,
    SemiProductCategorySerializer,
    SemiProductSerializer,
    menu_image_rows,
    TechCardCategorySerializer,
    TechCardCostQuerySerializer,
    TechCardDraftSerializer,
    TechCardDraftWriteSerializer,
    TechCardListItemSerializer,
    TechCardSerializer,
)


def serializer_context(request) -> dict:
    return {"request": request, "show_costs": can_see_costs(request.user)}


def protected_objects(instance) -> list[str]:
    collector = NestedObjects(using=router.db_for_write(type(instance)))
    collector.collect([instance])
    return sorted({str(obj) for obj in collector.protected})


def delete_unless_protected(instance) -> Response:
    protected = protected_objects(instance)
    if protected:
        return Response(
            {"detail": "Object is in use.", "protected": protected},
            status=status.HTTP_400_BAD_REQUEST,
        )
    instance.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


class MenuListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]
    serializer_class = None

    def get_queryset(self):
        raise NotImplementedError

    def get(self, request):
        serializer = self.serializer_class(
            self.get_queryset(),
            many=True,
            context=serializer_context(request),
        )
        return Response(serializer.data)

    @transaction.atomic
    def post(self, request):
        context = serializer_context(request)
        serializer = self.serializer_class(data=request.data, context=context)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(
            self.serializer_class(instance, context=context).data,
            status=status.HTTP_201_CREATED,
        )


class MenuDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]
    serializer_class = None

    def get_queryset(self):
        raise NotImplementedError

    def get(self, request, pk: int):
        instance = get_object_or_404(self.get_queryset(), pk=pk)
        return Response(self.serializer_class(instance, context=serializer_context(request)).data)

    @transaction.atomic
    def put(self, request, pk: int):
        instance = get_object_or_404(self.get_queryset(), pk=pk)
        context = serializer_context(request)
        serializer = self.serializer_class(instance, data=request.data, context=context)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(self.serializer_class(instance, context=context).data)

    @transaction.atomic
    def delete(self, request, pk: int):
        return delete_unless_protected(get_object_or_404(self.get_queryset(), pk=pk))


class IngredientCategoryListView(MenuListView):
    serializer_class = IngredientCategorySerializer

    def get_queryset(self):
        return IngredientCategory.objects.all()


class IngredientCategoryDetailView(MenuDetailView):
    serializer_class = IngredientCategorySerializer

    def get_queryset(self):
        return IngredientCategory.objects.all()


class IngredientListView(MenuListView):
    permission_classes = [IsAuthenticated, SectionPermission("menu", also_view=("orders",))]
    serializer_class = IngredientSerializer

    def get_queryset(self):
        return Ingredient.objects.select_related("category")


class IngredientDetailView(MenuDetailView):
    permission_classes = [IsAuthenticated, SectionPermission("menu", also_view=("orders",))]
    serializer_class = IngredientSerializer

    def get_queryset(self):
        return Ingredient.objects.select_related("category")


class RecomputeIngredientCostView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu"), HasPerm("view_costs")]

    @transaction.atomic
    def post(self, request, pk: int):
        get_object_or_404(Ingredient, pk=pk)
        recompute_costs()
        ingredient = get_object_or_404(Ingredient.objects.select_related("category"), pk=pk)
        return Response(IngredientSerializer(ingredient, context=serializer_context(request)).data)


class AssignIngredientCategoryView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    @transaction.atomic
    def post(self, request):
        serializer = AssignIngredientCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = serializer.validated_data["category"]
        category_id = None if category is None else category.pk
        for ingredient in Ingredient.objects.filter(pk__in=serializer.validated_data["ids"]):
            if ingredient.category_id == category_id:
                continue
            ingredient.category = category
            ingredient.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SetIngredientInventoryBlankView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    @transaction.atomic
    def post(self, request):
        serializer = SetIngredientInventoryBlankSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        in_inventory_blank = serializer.validated_data["in_inventory_blank"]
        for ingredient in Ingredient.objects.filter(pk__in=serializer.validated_data["ids"]):
            if ingredient.in_inventory_blank == in_inventory_blank:
                continue
            ingredient.in_inventory_blank = in_inventory_blank
            ingredient.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SemiProductCategoryListView(MenuListView):
    serializer_class = SemiProductCategorySerializer

    def get_queryset(self):
        return SemiProductCategory.objects.all()


class SemiProductCategoryDetailView(MenuDetailView):
    serializer_class = SemiProductCategorySerializer

    def get_queryset(self):
        return SemiProductCategory.objects.all()


class SemiProductListView(MenuListView):
    permission_classes = [IsAuthenticated, SectionPermission("menu", also_view=("orders",))]
    serializer_class = SemiProductSerializer

    def get_queryset(self):
        return SemiProduct.objects.select_related("category").prefetch_related("images")


class SemiProductDetailView(MenuDetailView):
    permission_classes = [IsAuthenticated, SectionPermission("menu", also_view=("orders",))]
    serializer_class = SemiProductSerializer

    def get_queryset(self):
        return SemiProduct.objects.select_related("category").prefetch_related("images")


class SemiProductCloneView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    def post(self, request, pk: int):
        source = get_object_or_404(SemiProduct, pk=pk)
        serializer = CloneNameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = clone_semi_product(source, serializer.validated_data["name"])
        return Response(
            SemiProductSerializer(instance, context=serializer_context(request)).data,
            status=status.HTTP_201_CREATED,
        )


class AssignSemiProductCategoryView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    @transaction.atomic
    def post(self, request):
        serializer = AssignSemiProductCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = serializer.validated_data["category"]
        category_id = None if category is None else category.pk
        for semi_product in SemiProduct.objects.filter(pk__in=serializer.validated_data["ids"]):
            if semi_product.category_id == category_id:
                continue
            semi_product.category = category
            semi_product.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ModifierGroupListView(MenuListView):
    permission_classes = [IsAuthenticated, SectionPermission("menu", also_view=("orders",))]
    serializer_class = ModifierGroupSerializer

    def get_queryset(self):
        return ModifierGroup.objects.all()


class ModifierGroupDetailView(MenuDetailView):
    permission_classes = [IsAuthenticated, SectionPermission("menu", also_view=("orders",))]
    serializer_class = ModifierGroupSerializer

    def get_queryset(self):
        return ModifierGroup.objects.all()


class TechCardCategoryListView(MenuListView):
    serializer_class = TechCardCategorySerializer

    def get_queryset(self):
        return TechCardCategory.objects.all()


class TechCardCategoryDetailView(MenuDetailView):
    serializer_class = TechCardCategorySerializer

    def get_queryset(self):
        return TechCardCategory.objects.all()


class TechCardListLiteView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    def get(self, request):
        queryset = (
            TechCard.objects.select_related("category")
            .prefetch_related("images")
            .annotate(
                components_count=Count("lines", distinct=True),
                sections_count=Count("sections", distinct=True),
                groups_count=Count("modifier_groups", distinct=True),
            )
        )
        serializer = TechCardListItemSerializer(queryset, many=True, context=serializer_context(request))
        return Response(serializer.data)


class TechCardListView(MenuListView):
    permission_classes = [IsAuthenticated, SectionPermission("menu", also_view=("orders", "finished", "inventory"))]
    serializer_class = TechCardSerializer

    def get_queryset(self):
        return TechCard.objects.select_related("category").prefetch_related("images")

    def get(self, request):
        with recipe_query_cache():
            return super().get(request)


class TechCardDetailView(MenuDetailView):
    permission_classes = [IsAuthenticated, SectionPermission("menu", also_view=("orders",))]
    serializer_class = TechCardSerializer

    def get_queryset(self):
        return TechCard.objects.select_related("category").prefetch_related("images")


class TechCardCloneView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    def post(self, request, pk: int):
        source = get_object_or_404(TechCard, pk=pk)
        serializer = CloneNameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = clone_tech_card(source, serializer.validated_data["name"])
        return Response(
            TechCardSerializer(instance, context=serializer_context(request)).data,
            status=status.HTTP_201_CREATED,
        )


class AssignTechCardCategoryView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    @transaction.atomic
    def post(self, request):
        serializer = AssignTechCardCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = serializer.validated_data["category"]
        category_id = None if category is None else category.pk
        for tech_card in TechCard.objects.filter(pk__in=serializer.validated_data["ids"]):
            if tech_card.category_id == category_id:
                continue
            tech_card.category = category
            tech_card.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TechCardCostView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, HasPerm("view_costs")]

    def get(self, request, pk: int):
        tech_card = get_object_or_404(TechCard, pk=pk)
        query = TechCardCostQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        weight_kg = query.validated_data.get("weight_kg")
        if tech_card.kind == TechCard.KIND_WEIGHTED and weight_kg is None:
            return Response(
                {"weight_kg": ["Weight is required for a per kilogram tech card."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        cost = tech_card_cost(tech_card, query.modifier_pairs(), weight_kg)
        return Response({"cost": str(cost)})


class MissingModifierLinesView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    def get(self, request):
        rows = []
        for tech_card in TechCard.objects.filter(is_active=True):
            for modifier in missing_modifier_compositions(tech_card):
                rows.append(
                    {
                        "tech_card": tech_card.pk,
                        "tech_card_name": tech_card.name,
                        "modifier": modifier.pk,
                        "modifier_name": modifier.name,
                        "group_name": modifier.group.name,
                    }
                )
        return Response(MissingModifierLineSerializer(rows, many=True).data)


class MenuImageCreateView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]
    parent_model = None
    image_model = None
    parent_attr = ""

    def post(self, request, pk: int):
        parent = get_object_or_404(self.parent_model, pk=pk)
        serializer = MenuImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        position = self.image_model.objects.filter(**{self.parent_attr: parent}).count()
        row = self.image_model.objects.create(
            **{self.parent_attr: parent, "image": serializer.validated_data["image"], "position": position}
        )
        return Response(menu_image_rows([row], request)[0], status=status.HTTP_201_CREATED)


class MenuImageDeleteView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]
    image_model = None
    parent_attr = ""

    def delete(self, request, pk: int, image_pk: int):
        row = get_object_or_404(self.image_model, pk=image_pk, **{f"{self.parent_attr}_id": pk})
        row.image.delete(save=False)
        row.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SemiProductImageCreateView(MenuImageCreateView):
    parent_model = SemiProduct
    image_model = SemiProductImage
    parent_attr = "semi_product"


class SemiProductImageDeleteView(MenuImageDeleteView):
    image_model = SemiProductImage
    parent_attr = "semi_product"


class TechCardImageCreateView(MenuImageCreateView):
    parent_model = TechCard
    image_model = TechCardImage
    parent_attr = "tech_card"


class TechCardImageDeleteView(MenuImageDeleteView):
    image_model = TechCardImage
    parent_attr = "tech_card"


IMPORT_EXTENSIONS = {"docx", "pages", "pdf"}


class TechCardImportView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]
    parser_classes = [MultiPartParser]

    def post(self, request):
        if "file" not in request.FILES:
            raise ValidationError({"file": "Upload a docx, pages, or pdf file."})
        upload = request.FILES["file"]
        extension = Path(upload.name).suffix.lower().lstrip(".")
        if extension not in IMPORT_EXTENSIONS:
            raise ValidationError({"file": "Upload a docx, pages, or pdf file."})
        return Response(recognize_tech_card(upload.name, upload.read()))


class TechCardDraftListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    def get(self, request):
        queryset = TechCardDraft.objects.select_related("updated_by")
        return Response(TechCardDraftSerializer(queryset, many=True).data)

    @transaction.atomic
    def put(self, request):
        write = TechCardDraftWriteSerializer(data=request.data)
        write.is_valid(raise_exception=True)
        data = write.validated_data
        client_id = data["client_id"]
        tech_card = data["tech_card"]
        client_updated_at = data["client_updated_at"]
        payload = data["payload"]
        raw_name = payload.get("name")
        name = raw_name if isinstance(raw_name, str) else ""
        if tech_card is not None:
            current = TechCardDraft.objects.select_for_update().filter(tech_card=tech_card).first()
        else:
            current = TechCardDraft.objects.select_for_update().filter(client_id=client_id).first()
        if current is not None and current.client_updated_at > client_updated_at:
            return Response(TechCardDraftSerializer(current).data, status=status.HTTP_409_CONFLICT)
        if current is not None and current.client_id != client_id:
            TechCardDraft.objects.filter(client_id=client_id).delete()
            current.client_id = client_id
        if current is None:
            current = TechCardDraft(client_id=client_id)
        current.tech_card = tech_card
        current.name = name
        current.payload = payload
        current.client_updated_at = client_updated_at
        current.updated_by = request.user
        current.save()
        return Response(TechCardDraftSerializer(current).data)


class TechCardDraftDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("menu")]

    def delete(self, request, client_id):
        TechCardDraft.objects.filter(client_id=client_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

