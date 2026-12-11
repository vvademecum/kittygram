from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from .models import Cat, Category, Collection, CollectionItem, ModerationDecision, Report, ReportReason
from django.contrib.auth.models import User


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = '__all__'


class CatSerializer(serializers.ModelSerializer):
    @transaction.atomic
    def update(self, instance, validated_data):
        cat = get_object_or_404(Cat.objects.select_for_update(), pk=instance.pk, is_hidden=False)
        return super().update(cat, validated_data)

    def validate_birth_year(self, value):
        import datetime
        if value > datetime.date.today().year:
            raise serializers.ValidationError("Год рождения не может быть в будущем!")
        return value

    def validate_name(self, value):
        if not value.strip():
            raise serializers.ValidationError("Имя не может быть пустым!")
        return value

    class Meta:
        model = Cat
        fields = '__all__'
        read_only_fields = ['owner', 'is_hidden']


class CollectionItemSerializer(serializers.ModelSerializer):
    cat = CatSerializer(read_only=True)
    cat_id = serializers.PrimaryKeyRelatedField(queryset=Cat.objects.all(), source='cat', write_only=True)

    class Meta:
        model = CollectionItem
        fields = ['id', 'cat', 'cat_id', 'added_at']
        read_only_fields = ['added_at']


class CollectionSerializer(serializers.ModelSerializer):
    items = serializers.SerializerMethodField()
    owner_name = serializers.CharField(source='owner.username', read_only=True)

    class Meta:
        model = Collection
        fields = ['id', 'name', 'description', 'is_private', 'owner', 'owner_name', 'created_at', 'items']
        read_only_fields = ['owner', 'created_at']

    @extend_schema_field(CollectionItemSerializer(many=True))
    def get_items(self, collection):
        items = getattr(collection, 'visible_items', None)
        if items is None:
            items = collection.items.filter(cat__is_hidden=False).select_related('cat')
        return CollectionItemSerializer(items, many=True, context=self.context).data

    def validate_name(self, value):
        if not value.strip():
            raise serializers.ValidationError("Название подборки не может быть пустым!")
        return value

    def validate(self, data):
        request = self.context.get('request')
        if request and request.method == 'POST':
            if Collection.objects.filter(owner=request.user, name=data['name']).exists():
                raise serializers.ValidationError({"name": "Подборка с таким именем уже существует у владельца."})
        return data


class ReportReasonSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportReason
        fields = ['code', 'label']


class ReportCreateSerializer(serializers.Serializer):
    cat = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    reason = serializers.PrimaryKeyRelatedField(queryset=ReportReason.objects.all())
    description = serializers.CharField(max_length=1000, required=False, allow_blank=True, default='')

    @transaction.atomic
    def create(self, validated_data):
        reporter = self.context['request'].user
        cat_id = validated_data.pop('cat')
        cat = Cat.objects.select_for_update().filter(pk=cat_id, is_hidden=False).first()
        if cat is None or cat.owner_id == reporter.pk or not cat.collection_items.filter(
            collection__is_private=False,
        ).exists():
            raise serializers.ValidationError({'cat': 'Жалобу можно подать на доступную чужую карточку.'})

        report, created = Report.objects.get_or_create(
            cat=cat, reporter=reporter, defaults=validated_data,
        )
        if not created:
            raise serializers.ValidationError({'cat': 'Вы уже подали жалобу на эту карточку.'})
        return report


class ModerationDecisionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModerationDecision
        fields = ['outcome', 'note', 'moderator', 'created_at']
        read_only_fields = ['moderator', 'created_at']


REPORT_STATUSES = [('pending', 'На рассмотрении'), *ModerationDecision.Outcome.choices]


class ReportSerializer(serializers.ModelSerializer):
    decision = ModerationDecisionSerializer(read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = Report
        fields = ['id', 'cat', 'reporter', 'reason', 'description', 'created_at', 'status', 'decision']
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=REPORT_STATUSES))
    def get_status(self, report):
        decision = getattr(report, 'decision', None)
        return decision.outcome if decision else 'pending'
