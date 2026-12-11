from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from django.db import models, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import mixins
from .models import Cat, Category, Collection, CollectionItem, ModerationDecision, Report, ReportReason
from .serializers import (
    CatSerializer, CategorySerializer, CollectionSerializer, ModerationDecisionSerializer,
    REPORT_STATUSES, ReportCreateSerializer, ReportSerializer, ReportReasonSerializer,
)
from django_filters import rest_framework as filters
from rest_framework import filters as drf_filters

class IsOwnerOrReadOnly(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            if isinstance(obj, Collection):
                if obj.is_private and obj.owner != request.user:
                    return False
                return True
            return True
        return obj.owner == request.user


class IsCollectionOwnerOrReadOnly(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            if obj.collection.is_private and obj.collection.owner != request.user:
                return False
            return True
        return obj.collection.owner == request.user


class CatViewSet(viewsets.ModelViewSet):


    queryset = Cat.objects.order_by('pk')
    serializer_class = CatSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, IsOwnerOrReadOnly]

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    def get_queryset(self):
        user = self.request.user
        if user.is_staff and self.request.method in permissions.SAFE_METHODS:
            return self.queryset
        queryset = self.queryset.filter(is_hidden=False)
        if user.is_authenticated:
            return queryset.filter(
                models.Q(owner=user) | models.Q(collection_items__collection__is_private=False)
            ).distinct()
        return queryset.filter(collection_items__collection__is_private=False).distinct()


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]


class CollectionViewSet(viewsets.ModelViewSet):
    queryset = Collection.objects.select_related('owner').prefetch_related(
        models.Prefetch(
            'items', queryset=CollectionItem.objects.filter(cat__is_hidden=False).select_related('cat'),
            to_attr='visible_items',
        ),
    )
    serializer_class = CollectionSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, IsOwnerOrReadOnly]

    filter_backends = [filters.DjangoFilterBackend, drf_filters.SearchFilter, drf_filters.OrderingFilter]
    filterset_fields = ['is_private', 'created_at']
    search_fields = ['name', 'description']
    ordering_fields = ['name', 'created_at']
    ordering = ['-created_at']

    def get_queryset(self):
        user = self.request.user
        if user.is_authenticated:
            return self.queryset.filter(
                models.Q(is_private=False) | models.Q(owner=user)
            )
        return self.queryset.filter(is_private=False)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    @action(detail=True, methods=['post'], url_path='add-cat')
    def add_cat(self, request, pk=None):
        collection = self.get_object()
        if collection.owner != request.user:
            return Response({"detail": "Только владелец может добавлять котов в подборку."},
                            status=status.HTTP_403_FORBIDDEN)

        cat_id = request.data.get('cat_id')
        if not cat_id:
            return Response({"detail": "Не указан ID кота."}, status=status.HTTP_400_BAD_REQUEST)

        cat = get_object_or_404(Cat, id=cat_id, is_hidden=False)

        if CollectionItem.objects.filter(collection=collection, cat=cat).exists():
            return Response({"detail": "Этот кот уже есть в подборке."}, status=status.HTTP_400_BAD_REQUEST)

        CollectionItem.objects.create(collection=collection, cat=cat)
        return Response({"detail": "Кот успешно добавлен в подборку."}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='remove-cat')
    def remove_cat(self, request, pk=None):
        collection = self.get_object()
        if collection.owner != request.user:
            return Response({"detail": "Только владелец может удалять котов из подборки."},
                            status=status.HTTP_403_FORBIDDEN)

        cat_id = request.data.get('cat_id')
        if not cat_id:
            return Response({"detail": "Не указан ID кота."}, status=status.HTTP_400_BAD_REQUEST)

        item = get_object_or_404(CollectionItem, collection=collection, cat_id=cat_id)
        item.delete()
        return Response({"detail": "Кот успешно удален из подборки."}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='my-collections')
    def my_collections(self, request):
        if not request.user.is_authenticated:
            return Response({"detail": "Требуется авторизация."}, status=status.HTTP_401_UNAUTHORIZED)
        queryset = self.queryset.filter(owner=request.user)
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


class ReportReasonViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = ReportReason.objects.all()
    serializer_class = ReportReasonSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None


class ReportFilter(filters.FilterSet):
    status = filters.ChoiceFilter(choices=REPORT_STATUSES, method='filter_status')

    def filter_status(self, queryset, name, value):
        if value == 'pending':
            return queryset.filter(decision__isnull=True)
        return queryset.filter(decision__outcome=value)

    class Meta:
        model = Report
        fields = ['status', 'reason']


class ReportViewSet(
    mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Report.objects.select_related('decision')
    serializer_class = ReportSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.DjangoFilterBackend]
    filterset_class = ReportFilter

    def get_queryset(self):
        if self.request.user.is_staff:
            return self.queryset
        return self.queryset.filter(reporter=self.request.user)

    def filter_queryset(self, queryset):
        if self.action == 'list':
            return super().filter_queryset(queryset)
        return queryset

    def get_serializer_class(self):
        if self.action == 'create':
            return ReportCreateSerializer
        if self.action == 'review':
            return ModerationDecisionSerializer
        return super().get_serializer_class()

    @extend_schema(responses={201: ReportSerializer})
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report = serializer.save()
        return Response(ReportSerializer(report).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={201: ReportSerializer, 409: None})
    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAdminUser])
    @transaction.atomic
    def review(self, request, pk=None):
        report = get_object_or_404(Report.objects.select_for_update(), pk=pk)
        if ModerationDecision.objects.filter(report=report).exists():
            return Response(
                {'detail': 'Решение по этой жалобе уже принято.'},
                status=status.HTTP_409_CONFLICT,
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        decision = serializer.save(report=report, moderator=request.user)
        if decision.outcome == ModerationDecision.Outcome.HIDDEN:
            Cat.objects.filter(pk=report.cat_id).update(is_hidden=True)
        return Response(ReportSerializer(report).data, status=status.HTTP_201_CREATED)
