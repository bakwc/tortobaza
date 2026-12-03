from decimal import Decimal

from django.contrib.auth.models import User
from rest_framework import serializers

from accounts.models import UserProfile
from crm.manual_transactions import PAIR_NONE, create_manual_transaction
from crm.models import FinancialAccount, FinancialTransaction
from inventory.finished import assembly_name, finished_signature, stored_weight
from inventory.models import (
    FinishedGood,
    FinishedProduction,
    FinishedProductionLine,
    InventoryCount,
    InventoryCountLine,
    Production,
    StockMovement,
    Supplier,
    Supply,
    SupplyLine,
    SupplyReceipt,
    WriteOff,
    WriteOffLine,
    WriteOffLineModifier,
    WriteOffReason,
)
from inventory.services import ensure_finished_good
from menu.models import UNIT_PIECE, Ingredient, Modifier, SemiProduct, TechCard
from menu.recipes import order_item_errors


def show_costs(context: dict) -> bool:
    return context["show_costs"]


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ["id", "name", "phone", "comment"]


class WriteOffReasonSerializer(serializers.ModelSerializer):
    class Meta:
        model = WriteOffReason
        fields = ["id", "name"]


class SupplyLineInputSerializer(serializers.Serializer):
    ingredient = serializers.PrimaryKeyRelatedField(queryset=Ingredient.objects.all())
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    total = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))


def public_media_url(url: str) -> str:
    if url.startswith("/"):
        return url
    return f"/{url}"


class SupplyReceiptSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = SupplyReceipt
        fields = ["id", "image", "recognized"]

    def get_image(self, instance: SupplyReceipt) -> str:
        return public_media_url(instance.image.url)


def transaction_payload(transaction: FinancialTransaction | None) -> dict | None:
    if transaction is None:
        return None
    return {
        "id": transaction.pk,
        "date": transaction.date.isoformat(),
        "amount": str(transaction.amount),
        "counterparty_name": transaction.counterparty_name,
        "description": transaction.description,
        "account_name": transaction.account.name,
    }


class SupplyFinancialTransactionInputSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    description = serializers.CharField(allow_blank=True)

    def validate_account_id(self, value: int) -> int:
        if not FinancialAccount.objects.filter(pk=value).exists():
            raise serializers.ValidationError("Unknown account.")
        return value


class SupplySerializer(serializers.ModelSerializer):
    lines = SupplyLineInputSerializer(many=True, write_only=True)
    receipts = serializers.PrimaryKeyRelatedField(queryset=SupplyReceipt.objects.all(), many=True)
    financial_transactions = serializers.PrimaryKeyRelatedField(
        queryset=FinancialTransaction.objects.select_related("account"),
        many=True,
    )
    new_financial_transaction = SupplyFinancialTransactionInputSerializer(
        write_only=True,
        allow_null=True,
        default=None,
    )

    class Meta:
        model = Supply
        fields = [
            "id",
            "date",
            "supplier",
            "financial_transactions",
            "new_financial_transaction",
            "comment",
            "lines",
            "receipts",
            "created_at",
        ]
        read_only_fields = ["created_at"]
        extra_kwargs = {
            "supplier": {"required": True},
            "comment": {"required": True},
            "receipts": {"required": True},
        }

    def validate(self, attrs):
        new_transaction = attrs.get("new_financial_transaction")
        if new_transaction is None:
            return attrs
        if self.instance is not None:
            raise serializers.ValidationError(
                {"new_financial_transaction": "A financial transaction can only be created with a new supply."}
            )
        if not self.context["request"].user.has_perm("accounts.edit_finance"):
            raise serializers.ValidationError(
                {"new_financial_transaction": "You cannot create a financial transaction."}
            )
        return attrs

    def validate_financial_transactions(self, value: list[FinancialTransaction]) -> list[FinancialTransaction]:
        for transaction in value:
            if (
                transaction.kind != FinancialTransaction.KIND_EXPENSE
                or transaction.expense_type != FinancialTransaction.EXPENSE_PRODUCTS
            ):
                raise serializers.ValidationError("Only product expenses can be linked to a supply.")
            linked = Supply.objects.filter(financial_transactions=transaction)
            if self.instance is not None:
                linked = linked.exclude(pk=self.instance.pk)
            if linked.exists():
                raise serializers.ValidationError("This bank transaction is already linked to another supply.")
        return value

    def validate_lines(self, value: list[dict]) -> list[dict]:
        if not value:
            raise serializers.ValidationError("Add at least one line.")
        return value

    def validate_receipts(self, value: list[SupplyReceipt]) -> list[SupplyReceipt]:
        for receipt in value:
            if receipt.supply_id is not None and (self.instance is None or receipt.supply_id != self.instance.pk):
                raise serializers.ValidationError("This receipt is already linked to another supply.")
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["supplier_name"] = instance.supplier.name if instance.supplier_id is not None else None
        data["financial_transactions"] = [
            transaction_payload(transaction) for transaction in instance.financial_transactions.all()
        ]
        lines = []
        total = Decimal("0")
        for line in instance.lines.select_related("ingredient"):
            total += line.total
            lines.append(
                {
                    "id": line.pk,
                    "ingredient": line.ingredient_id,
                    "name": line.ingredient.name,
                    "unit": line.ingredient.unit,
                    "quantity": str(line.quantity),
                    "total": str(line.total),
                }
            )
        data["lines"] = lines
        data["receipts"] = [
            {"id": receipt.pk, "image": public_media_url(receipt.image.url)} for receipt in instance.receipts.all()
        ]
        data["total"] = str(total)
        data["waybill"] = None
        if instance.waybill_id is not None:
            waybill = instance.waybill
            data["waybill"] = {
                "id": waybill.pk,
                "waybill_number": waybill.waybill_number,
                "create_date": waybill.create_date.isoformat(),
                "full_amount": str(waybill.full_amount),
            }
        return data

    def create(self, validated_data):
        lines = validated_data.pop("lines")
        receipts = validated_data.pop("receipts")
        transactions = validated_data.pop("financial_transactions")
        new_transaction = validated_data.pop("new_financial_transaction")
        validated_data["created_by"] = self.context["request"].user
        instance = Supply.objects.create(**validated_data)
        if new_transaction is not None:
            transactions.append(self._create_payment(instance, new_transaction))
        instance.financial_transactions.set(transactions)
        self._save_lines(instance, lines)
        self._save_receipts(instance, receipts)
        return instance

    def update(self, instance, validated_data):
        lines = validated_data.pop("lines")
        receipts = validated_data.pop("receipts")
        transactions = validated_data.pop("financial_transactions")
        validated_data.pop("new_financial_transaction")
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        instance.financial_transactions.set(transactions)
        self._save_lines(instance, lines)
        self._save_receipts(instance, receipts)
        return instance

    def _create_payment(self, instance: Supply, data: dict) -> FinancialTransaction:
        supplier = instance.supplier
        return create_manual_transaction(
            {
                "account_id": data["account_id"],
                "date": instance.date,
                "amount": -data["amount"],
                "kind": FinancialTransaction.KIND_EXPENSE,
                "income_type": "",
                "expense_type": FinancialTransaction.EXPENSE_PRODUCTS,
                "counterparty_name": "" if supplier is None else supplier.name,
                "counterparty_iban": "",
                "description": data["description"],
                "crm_order_ids": [],
                "transfer_pair": PAIR_NONE,
                "matched_transaction_id": None,
                "counterpart": None,
            }
        )

    def _save_lines(self, instance: Supply, lines: list[dict]) -> None:
        instance.lines.all().delete()
        for line in lines:
            SupplyLine.objects.create(supply=instance, **line)

    def _save_receipts(self, instance: Supply, receipts: list[SupplyReceipt]) -> None:
        instance.receipts.exclude(pk__in=[receipt.pk for receipt in receipts]).delete()
        for receipt in receipts:
            receipt.supply = instance
            receipt.save(update_fields=["supply"])
        instance._prefetched_objects_cache = {}


class ProductionSerializer(serializers.ModelSerializer):
    semi_product = serializers.PrimaryKeyRelatedField(queryset=SemiProduct.objects.filter(is_produced=True))
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))

    class Meta:
        model = Production
        fields = ["id", "date", "semi_product", "quantity", "comment", "created_at"]
        read_only_fields = ["created_at"]
        extra_kwargs = {"comment": {"required": True}}

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["semi_product_name"] = instance.semi_product.name
        data["unit"] = instance.semi_product.unit
        data["created_by_name"] = user_name(instance.created_by)
        data["consumed"] = movement_payloads(
            instance.movements.filter(kind=StockMovement.KIND_PRODUCTION_OUT),
            self.context,
        )
        if show_costs(self.context):
            output = instance.movements.filter(kind=StockMovement.KIND_PRODUCTION_IN).first()
            data["unit_cost"] = str(output.unit_cost) if output is not None else None
        return data

    def create(self, validated_data):
        validated_data["created_by"] = self.context["request"].user
        return Production.objects.create(**validated_data)


class FinishedModifierInputSerializer(serializers.Serializer):
    modifier = serializers.PrimaryKeyRelatedField(queryset=Modifier.objects.all())
    quantity = serializers.IntegerField(min_value=1)


class FinishedProductionLineInputSerializer(serializers.Serializer):
    tech_card = serializers.PrimaryKeyRelatedField(queryset=TechCard.objects.all())
    weight_kg = serializers.DecimalField(max_digits=8, decimal_places=3, allow_null=True)
    modifiers = FinishedModifierInputSerializer(many=True)
    quantity = serializers.IntegerField(min_value=1)


class FinishedProductionSerializer(serializers.ModelSerializer):
    lines = FinishedProductionLineInputSerializer(many=True, write_only=True)
    created_by = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        allow_null=True,
    )

    class Meta:
        model = FinishedProduction
        fields = ["id", "date", "comment", "lines", "created_by", "created_at"]
        read_only_fields = ["created_at"]
        extra_kwargs = {"comment": {"required": True}}

    def validate(self, attrs):
        user = self.context["request"].user
        chosen = attrs["created_by"]
        if user.is_staff:
            if chosen is None:
                raise serializers.ValidationError({"created_by": "This field is required."})
            return attrs
        if self.instance is None:
            if chosen != user:
                raise serializers.ValidationError({"created_by": "You can only record yourself."})
            return attrs
        if chosen != self.instance.created_by:
            raise serializers.ValidationError({"created_by": "You cannot change who made this."})
        return attrs

    def validate_lines(self, value: list[dict]) -> list[dict]:
        if not value:
            raise serializers.ValidationError("Add at least one line.")
        signatures = []
        for line in value:
            tech_card = line["tech_card"]
            modifiers = [(row["modifier"], row["quantity"]) for row in line["modifiers"]]
            if tech_card.kind == TechCard.KIND_PIECE and line["weight_kg"] is not None:
                raise serializers.ValidationError("A piece tech card cannot have a weight.")
            weight = None if tech_card.kind == TechCard.KIND_PIECE else line["weight_kg"]
            errors = order_item_errors(tech_card, weight, modifiers)
            if errors:
                raise serializers.ValidationError(errors)
            stored = stored_weight(tech_card, line["weight_kg"])
            line["weight_kg"] = stored
            pairs = [(row["modifier"].pk, row["quantity"]) for row in line["modifiers"]]
            signatures.append(finished_signature(tech_card.pk, stored, pairs))
        if len(signatures) != len(set(signatures)):
            raise serializers.ValidationError("Each assembly can be added only once.")
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["created_by_id"] = instance.created_by_id
        data["created_by_name"] = person_name(instance.created_by)
        rows = instance.lines.select_related("finished_good__tech_card").prefetch_related(
            "finished_good__modifiers__modifier",
            "movements",
        )
        lines = []
        for line in rows:
            good = line.finished_good
            payload = {
                "id": line.pk,
                "finished_good": good.pk,
                "name": good.name,
                "tech_card": good.tech_card_id,
                "weight_kg": None if good.weight_kg is None else str(good.weight_kg),
                "modifiers": [
                    {"modifier": row.modifier_id, "name": row.modifier.name, "quantity": row.quantity}
                    for row in good.modifiers.all()
                ],
                "quantity": line.quantity,
            }
            if show_costs(self.context):
                output = next(
                    (movement for movement in line.movements.all() if movement.kind == StockMovement.KIND_PRODUCTION_IN),
                    None,
                )
                payload["unit_cost"] = None if output is None else str(output.unit_cost)
            lines.append(payload)
        data["lines"] = lines
        consumed = StockMovement.objects.filter(
            finished_production_line__production=instance,
            kind=StockMovement.KIND_PRODUCTION_OUT,
        )
        data["consumed"] = movement_payloads(consumed, self.context)
        return data

    def create(self, validated_data):
        lines = validated_data.pop("lines")
        instance = FinishedProduction.objects.create(**validated_data)
        self._save_lines(instance, lines)
        return instance

    def update(self, instance, validated_data):
        lines = validated_data.pop("lines")
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        self._save_lines(instance, lines)
        return instance

    def _save_lines(self, instance: FinishedProduction, lines: list[dict]) -> None:
        instance.lines.all().delete()
        for line in lines:
            good = ensure_finished_good(
                line["tech_card"],
                line["weight_kg"],
                [(row["modifier"], row["quantity"]) for row in line["modifiers"]],
            )
            FinishedProductionLine.objects.create(production=instance, finished_good=good, quantity=line["quantity"])


class FinishedGoodSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    unit = serializers.CharField()

    def to_representation(self, instance):
        return {"id": instance.pk, "name": instance.name, "unit": instance.unit}


def user_name(user) -> str | None:
    if user is None:
        return None
    return user.get_full_name() or user.username


def person_name(user) -> str | None:
    if user is None:
        return None
    internal = UserProfile.objects.filter(user_id=user.pk).values_list("internal_name", flat=True).first()
    if internal is not None and internal.strip():
        return internal.strip()
    return user.get_full_name() or user.username


class WriteOffLineInputSerializer(serializers.Serializer):
    ingredient = serializers.PrimaryKeyRelatedField(queryset=Ingredient.objects.all(), allow_null=True)
    semi_product = serializers.PrimaryKeyRelatedField(queryset=SemiProduct.objects.all(), allow_null=True)
    tech_card = serializers.PrimaryKeyRelatedField(queryset=TechCard.objects.all(), allow_null=True)
    weight_kg = serializers.DecimalField(max_digits=8, decimal_places=3, allow_null=True)
    modifiers = FinishedModifierInputSerializer(many=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))

    def validate(self, attrs):
        ingredient = attrs["ingredient"]
        semi_product = attrs["semi_product"]
        tech_card = attrs["tech_card"]
        components = (ingredient is not None) + (semi_product is not None)
        if tech_card is None:
            if components != 1:
                raise serializers.ValidationError("Pass exactly one of ingredient or semi_product.")
            if attrs["weight_kg"] is not None or attrs["modifiers"]:
                raise serializers.ValidationError("Only a tech card line can have a weight or modifiers.")
            return attrs
        if components != 0:
            raise serializers.ValidationError("A finished product line cannot include an ingredient or semi-product.")
        modifiers = [(row["modifier"], row["quantity"]) for row in attrs["modifiers"]]
        if tech_card.kind == TechCard.KIND_PIECE and attrs["weight_kg"] is not None:
            raise serializers.ValidationError("A piece tech card cannot have a weight.")
        weight = None if tech_card.kind == TechCard.KIND_PIECE else attrs["weight_kg"]
        errors = order_item_errors(tech_card, weight, modifiers)
        if errors:
            raise serializers.ValidationError(errors)
        attrs["weight_kg"] = stored_weight(tech_card, attrs["weight_kg"])
        if attrs["quantity"] != attrs["quantity"].to_integral_value() or attrs["quantity"] < 1:
            raise serializers.ValidationError("Finished good quantity must be a whole number of pieces.")
        return attrs


def stock_component_payload(line) -> dict:
    component = line.component
    return {
        "id": line.pk,
        "ingredient": line.ingredient_id,
        "semi_product": line.semi_product_id,
        "finished_good": line.finished_good_id,
        "name": component.name,
        "unit": component.unit,
    }


def write_off_line_payload(line: WriteOffLine) -> dict:
    if line.tech_card_id is not None:
        modifier_rows = sorted(line.modifiers.all(), key=lambda item: item.modifier_id)
        return {
            "id": line.pk,
            "ingredient": None,
            "semi_product": None,
            "finished_good": line.finished_good_id,
            "name": assembly_name(
                line.tech_card.name,
                line.weight_kg,
                [(row.modifier.name, row.quantity) for row in modifier_rows],
            ),
            "unit": UNIT_PIECE,
            "quantity": str(line.quantity),
            "tech_card": line.tech_card_id,
            "weight_kg": None if line.weight_kg is None else str(line.weight_kg),
            "modifiers": [
                {"modifier": row.modifier_id, "name": row.modifier.name, "quantity": row.quantity}
                for row in modifier_rows
            ],
        }
    if line.finished_good_id is not None:
        good = line.finished_good
        modifier_rows = sorted(good.modifiers.all(), key=lambda item: item.modifier_id)
        return {
            "id": line.pk,
            "ingredient": None,
            "semi_product": None,
            "finished_good": good.pk,
            "name": good.name,
            "unit": good.unit,
            "quantity": str(line.quantity),
            "tech_card": good.tech_card_id,
            "weight_kg": None if good.weight_kg is None else str(good.weight_kg),
            "modifiers": [
                {"modifier": row.modifier_id, "name": row.modifier.name, "quantity": row.quantity}
                for row in modifier_rows
            ],
        }
    component = line.component
    return {
        "id": line.pk,
        "ingredient": line.ingredient_id,
        "semi_product": line.semi_product_id,
        "finished_good": None,
        "name": component.name,
        "unit": component.unit,
        "quantity": str(line.quantity),
        "tech_card": None,
        "weight_kg": None,
        "modifiers": [],
    }


class WriteOffSerializer(serializers.ModelSerializer):
    lines = WriteOffLineInputSerializer(many=True, write_only=True)

    class Meta:
        model = WriteOff
        fields = ["id", "date", "reason", "comment", "lines", "created_at"]
        read_only_fields = ["created_at"]
        extra_kwargs = {"comment": {"required": True}}

    def validate_lines(self, value: list[dict]) -> list[dict]:
        if not value:
            raise serializers.ValidationError("Add at least one line.")
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["reason_name"] = instance.reason.name
        data["created_by_name"] = user_name(instance.created_by)
        data["lines"] = [
            write_off_line_payload(line)
            for line in instance.lines.select_related(
                "ingredient",
                "semi_product",
                "tech_card",
                "finished_good__tech_card",
            ).prefetch_related("modifiers__modifier", "finished_good__modifiers__modifier")
        ]
        if show_costs(self.context):
            total = Decimal("0")
            for movement in StockMovement.objects.filter(write_off_line__write_off=instance):
                total -= movement.quantity * movement.unit_cost
            data["total_cost"] = str(total.quantize(Decimal("0.01")))
        return data

    def create(self, validated_data):
        lines = validated_data.pop("lines")
        validated_data["created_by"] = self.context["request"].user
        instance = WriteOff.objects.create(**validated_data)
        self._save_lines(instance, lines)
        return instance

    def update(self, instance, validated_data):
        lines = validated_data.pop("lines")
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        self._save_lines(instance, lines)
        return instance

    def _save_lines(self, instance: WriteOff, lines: list[dict]) -> None:
        instance.lines.all().delete()
        for line in lines:
            modifiers = line["modifiers"]
            created = WriteOffLine.objects.create(
                write_off=instance,
                ingredient=line["ingredient"],
                semi_product=line["semi_product"],
                tech_card=line["tech_card"],
                weight_kg=line["weight_kg"],
                quantity=line["quantity"],
            )
            for row in modifiers:
                WriteOffLineModifier.objects.create(
                    line=created,
                    modifier=row["modifier"],
                    quantity=row["quantity"],
                )


class InventoryCountLineInputSerializer(serializers.Serializer):
    ingredient = serializers.PrimaryKeyRelatedField(queryset=Ingredient.objects.all(), allow_null=True)
    semi_product = serializers.PrimaryKeyRelatedField(
        queryset=SemiProduct.objects.filter(is_produced=True),
        allow_null=True,
    )
    finished_good = serializers.PrimaryKeyRelatedField(queryset=FinishedGood.objects.all(), allow_null=True)
    actual_quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0"))

    def validate(self, attrs):
        chosen = [attrs["ingredient"], attrs["semi_product"], attrs["finished_good"]]
        if sum(item is not None for item in chosen) != 1:
            raise serializers.ValidationError("Pass exactly one of ingredient, semi_product, or finished_good.")
        if attrs["finished_good"] is not None and attrs["actual_quantity"] != attrs["actual_quantity"].to_integral_value():
            raise serializers.ValidationError("Finished good quantity must be a whole number of pieces.")
        return attrs


class InventoryCountSerializer(serializers.ModelSerializer):
    lines = InventoryCountLineInputSerializer(many=True, write_only=True)

    class Meta:
        model = InventoryCount
        fields = ["id", "date", "status", "comment", "lines", "created_at", "closed_at"]
        read_only_fields = ["status", "created_at", "closed_at"]
        extra_kwargs = {"comment": {"required": True}}

    def validate(self, attrs):
        if self.instance is not None and self.instance.status == InventoryCount.STATUS_CLOSED:
            raise serializers.ValidationError("A closed inventory count cannot be edited.")
        keys = []
        for line in attrs["lines"]:
            if line["ingredient"] is not None:
                keys.append(("ingredient", line["ingredient"].pk))
            elif line["semi_product"] is not None:
                keys.append(("semi", line["semi_product"].pk))
            else:
                keys.append(("finished", line["finished_good"].pk))
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError("Each item can be counted only once.")
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["created_by_name"] = user_name(instance.created_by)
        lines = []
        for line in instance.lines.select_related(
            "ingredient",
            "semi_product",
            "finished_good__tech_card",
        ).prefetch_related("finished_good__modifiers__modifier"):
            payload = stock_component_payload(line)
            payload["actual_quantity"] = str(line.actual_quantity)
            payload["expected_quantity"] = (
                str(line.expected_quantity) if line.expected_quantity is not None else None
            )
            lines.append(payload)
        data["lines"] = lines
        return data

    def create(self, validated_data):
        lines = validated_data.pop("lines")
        validated_data["created_by"] = self.context["request"].user
        instance = InventoryCount.objects.create(**validated_data)
        self._save_lines(instance, lines)
        return instance

    def update(self, instance, validated_data):
        lines = validated_data.pop("lines")
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        self._save_lines(instance, lines)
        return instance

    def _save_lines(self, instance: InventoryCount, lines: list[dict]) -> None:
        instance.lines.all().delete()
        for line in lines:
            InventoryCountLine.objects.create(count=instance, **line)


def movement_document(movement: StockMovement) -> dict:
    if movement.supply_line_id is not None:
        return {"type": "supply", "id": movement.supply_line.supply_id}
    if movement.finished_production_line_id is not None:
        return {"type": "finished_production", "id": movement.finished_production_line.production_id}
    if movement.production_id is not None:
        return {"type": "production", "id": movement.production_id}
    if movement.crm_order_id is not None:
        return {"type": "crm_order", "id": movement.crm_order_id}
    if movement.write_off_line_id is not None:
        return {"type": "write_off", "id": movement.write_off_line.write_off_id}
    return {"type": "inventory_count", "id": movement.inventory_count_line.count_id}


def movement_payloads(movements, context: dict) -> list[dict]:
    rows = []
    for movement in movements.select_related(
        "ingredient",
        "semi_product",
        "finished_good__tech_card",
        "supply_line",
        "finished_production_line",
        "write_off_line",
        "inventory_count_line",
    ).prefetch_related("finished_good__modifiers__modifier"):
        component = movement.component
        row = {
            "id": movement.pk,
            "date": movement.date.isoformat(),
            "kind": movement.kind,
            "ingredient": movement.ingredient_id,
            "semi_product": movement.semi_product_id,
            "finished_good": movement.finished_good_id,
            "name": component.name,
            "unit": component.unit,
            "quantity": str(movement.quantity),
            "document": movement_document(movement),
        }
        if show_costs(context):
            row["unit_cost"] = str(movement.unit_cost)
        rows.append(row)
    return rows


class StockQuerySerializer(serializers.Serializer):
    date = serializers.DateField(required=False)


class MovementQuerySerializer(serializers.Serializer):
    ingredient = serializers.PrimaryKeyRelatedField(queryset=Ingredient.objects.all(), required=False)
    semi_product = serializers.PrimaryKeyRelatedField(queryset=SemiProduct.objects.all(), required=False)
    finished_good = serializers.PrimaryKeyRelatedField(queryset=FinishedGood.objects.all(), required=False)

    def validate(self, attrs):
        present = [key for key in ("ingredient", "semi_product", "finished_good") if key in attrs]
        if len(present) != 1:
            raise serializers.ValidationError("Pass exactly one of ingredient, semi_product, or finished_good.")
        return attrs


class FinancialTransactionQuerySerializer(serializers.Serializer):
    supply = serializers.IntegerField(required=False)
