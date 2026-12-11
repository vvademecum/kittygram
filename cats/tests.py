from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from .models import Cat, Collection, CollectionItem, ModerationDecision, Report


class ReportAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username='owner')
        cls.reporter = User.objects.create_user(username='reporter')
        cls.other = User.objects.create_user(username='other')
        cls.moderator = User.objects.create_user(username='moderator', is_staff=True)
        cls.cat = Cat.objects.create(owner=cls.owner, name='Барсик', color='рыжий', birth_year=2022)
        cls.collection = Collection.objects.create(owner=cls.owner, name='Открытая подборка')
        CollectionItem.objects.create(collection=cls.collection, cat=cls.cat)

    def authenticate(self, user=None):
        if user is None:
            self.client.credentials()
            return
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {AccessToken.for_user(user)}')

    def submit_report(self, **overrides):
        return self.client.post(
            reverse('report-list'),
            {'cat': self.cat.pk, 'reason': 'spam', **overrides},
            format='json',
        )

    def create_report(self):
        return Report.objects.create(cat=self.cat, reporter=self.reporter, reason_id='spam')

    def review(self, report, outcome, note='Карточка проверена'):
        return self.client.post(
            reverse('report-review', args=[report.pk]),
            {'outcome': outcome, 'note': note},
            format='json',
        )

    def test_guest_requires_jwt(self):
        self.assertEqual(self.submit_report().status_code, 401)
        self.assertEqual(self.client.get(reverse('report-list')).status_code, 401)

    def test_submission_and_duplicate(self):
        self.authenticate(self.reporter)
        response = self.submit_report(reporter=self.other.pk, status='hidden')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['reporter'], self.reporter.pk)
        self.assertEqual(response.data['status'], 'pending')
        self.assertIsNone(response.data['decision'])
        self.assertEqual(self.submit_report().status_code, 400)
        self.assertEqual(Report.objects.count(), 1)

    def test_submission_validates_reason_and_card_visibility(self):
        self.authenticate(self.reporter)
        self.assertEqual(self.submit_report(cat=self.cat.pk + 1).status_code, 400)
        self.assertEqual(self.submit_report(reason='unknown').status_code, 400)
        self.assertEqual(self.submit_report(description='x' * 1001).status_code, 400)
        self.collection.is_private = True
        self.collection.save(update_fields=['is_private'])
        self.assertEqual(self.submit_report().status_code, 400)
        self.authenticate(self.owner)
        self.assertEqual(self.submit_report().status_code, 400)

    def test_reports_are_scoped_to_author_and_review_is_reserved_for_staff(self):
        report = self.create_report()
        self.authenticate(self.other)
        self.assertEqual(self.client.get(reverse('report-list')).data['count'], 0)
        detail_url = reverse('report-detail', args=[report.pk])
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        self.authenticate(self.reporter)
        self.assertEqual(self.client.get(detail_url).status_code, 200)
        self.assertEqual(self.review(report, 'hidden').status_code, 403)

    def test_staff_can_filter_and_dismiss(self):
        report = self.create_report()
        self.authenticate(self.moderator)
        url = reverse('report-list')
        response = self.client.get(url, {'status': 'pending', 'reason': 'spam'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(self.client.get(url, {'reason': 'other'}).data['count'], 0)
        self.assertEqual(self.client.get(url, {'status': 'invalid'}).status_code, 400)
        self.assertEqual(self.review(report, 'dismissed', note=' ').status_code, 400)
        invalid_url = reverse('report-review', args=['invalid-id'])
        self.assertEqual(self.client.post(invalid_url).status_code, 404)
        response = self.review(report, 'dismissed')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['status'], 'dismissed')
        self.assertEqual(response.data['decision']['moderator'], self.moderator.pk)
        self.assertEqual(self.client.get(url, {'status': 'pending'}).data['count'], 0)
        self.cat.refresh_from_db()
        self.assertFalse(self.cat.is_hidden)

    def test_hidden_card_disappears_from_every_public_api_representation(self):
        report = self.create_report()
        cat_url = reverse('cat-detail', args=[self.cat.pk])
        collection_url = reverse('collection-detail', args=[self.collection.pk])
        self.assertEqual(self.client.get(cat_url).status_code, 200)
        self.assertEqual(len(self.client.get(collection_url).data['items']), 1)
        self.authenticate(self.moderator)
        self.assertEqual(self.review(report, 'hidden').status_code, 201)
        self.assertEqual(self.review(report, 'dismissed').status_code, 409)
        self.assertEqual(ModerationDecision.objects.count(), 1)
        self.assertTrue(self.client.get(cat_url).data['is_hidden'])
        self.authenticate()
        self.assertEqual(self.client.get(cat_url).status_code, 404)
        self.assertEqual(self.client.get(reverse('cat-list')).data['count'], 0)
        self.assertEqual(self.client.get(collection_url).data['items'], [])
        self.authenticate(self.owner)
        self.assertEqual(self.client.patch(cat_url, {'name': 'Мурзик'}).status_code, 404)
        add_url = reverse('collection-add-cat', args=[self.collection.pk])
        self.assertEqual(self.client.post(add_url, {'cat_id': self.cat.pk}).status_code, 404)
        self.authenticate(self.other)
        self.assertEqual(self.submit_report().status_code, 400)

    def test_dictionary_and_unsupported_method(self):
        self.authenticate(self.reporter)
        reasons = self.client.get(reverse('reportreason-list'))
        self.assertEqual(reasons.status_code, 200)
        self.assertEqual({row['code'] for row in reasons.data}, {'other', 'spam', 'inappropriate'})
        url = reverse('report-detail', args=[self.create_report().pk])
        self.assertEqual(self.client.patch(url, {'status': 'hidden'}, format='json').status_code, 405)
