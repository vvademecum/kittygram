from django.db import models
from django.contrib.auth.models import User


class Category(models.Model):
    name = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name


class Cat(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='cats')
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, related_name='cats')

    name = models.CharField(max_length=16)
    color = models.CharField(max_length=16)
    birth_year = models.IntegerField()
    image = models.ImageField(upload_to='cats/images/', null=True, blank=True)
    is_hidden = models.BooleanField(default=False)

    class Meta:
        unique_together = ['name', 'owner']

    def __str__(self):
        return self.name


class Collection(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='collections')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    is_private = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['owner', 'name'], name='unique_owner_collection')
        ]

    def __str__(self):
        return self.name


class CollectionItem(models.Model):
    collection = models.ForeignKey(Collection, on_delete=models.CASCADE, related_name='items')
    cat = models.ForeignKey(Cat, on_delete=models.CASCADE, related_name='collection_items')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['collection', 'cat']
        ordering = ['-added_at']

    def __str__(self):
        return f"{self.cat.name} in {self.collection.name}"


class ReportReason(models.Model):
    code = models.CharField(max_length=16, primary_key=True)
    label = models.CharField(max_length=80)

    class Meta:
        ordering = ['code']

    def __str__(self):
        return self.label


class Report(models.Model):
    cat = models.ForeignKey(Cat, on_delete=models.CASCADE, related_name='reports')
    reporter = models.ForeignKey(User, on_delete=models.CASCADE, related_name='cat_reports')
    reason = models.ForeignKey(ReportReason, db_column='reason', on_delete=models.PROTECT)
    description = models.CharField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.UniqueConstraint(fields=['reporter', 'cat'], name='unique_report_per_cat'),
        ]


class ModerationDecision(models.Model):
    class Outcome(models.TextChoices):
        DISMISSED = 'dismissed', 'Отклонена'
        HIDDEN = 'hidden', 'Карточка скрыта'

    report = models.OneToOneField(Report, on_delete=models.CASCADE, related_name='decision')
    moderator = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='moderation_decisions',
    )
    outcome = models.CharField(max_length=9, choices=Outcome.choices)
    note = models.CharField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
