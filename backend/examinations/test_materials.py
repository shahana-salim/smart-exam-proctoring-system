from unittest.mock import patch

import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Institution, User
from .generation import GenerationRequest
from .materials import MAX_BYTES
from .models import MaterialPage, StudyMaterial


def pdf(*texts, locked=False, scanned=False):
    with pymupdf.open() as doc:
        for text in texts:
            page = doc.new_page()
            if text:
                page.insert_text((72, 72), text)
            if scanned:
                pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 40, 40), False)
                pix.clear_with(100)
                page.insert_image((0, 0, 100, 100), pixmap=pix)
        if locked:
            return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                               owner_pw='test-owner', user_pw='test-reader')
        return doc.tobytes()


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MaterialTests(APITestCase):
    url = '/api/study-materials/'

    def setUp(self):
        self.school = Institution.objects.create(name='College', code='COL', contact_email='c@example.org')
        self.examiner = User.objects.create_user(username='examiner', role='EXAMINER', institution=self.school)
        self.auth(self.examiner)

    def auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + str(RefreshToken.for_user(user).access_token))

    def upload(self, data, name='notes.pdf', mime='application/pdf'):
        return self.client.post(self.url, {'file': SimpleUploadedFile(name, data, mime)}, format='multipart')

    def add(self):
        result = self.upload(pdf('Chapter one', '', 'Chapter three'))
        self.assertEqual(result.status_code, 201, result.data)
        self.detail = self.url + str(result.data['id']) + '/'
        return result.data

    def test_pages_and_deletion(self):
        data = self.add()
        self.assertEqual((data['filename'], data['page_count'], data['status']), ('notes.pdf', 3, 'PARTIAL'))
        self.assertNotIn('original', data)
        self.assertNotIn('text', data)
        self.assertNotIn('url', data)
        self.assertEqual(self.client.get(self.url).data, [data])
        for n, text in enumerate(['Chapter one', '', 'Chapter three'], 1):
            response = self.client.get(self.detail + f'pages/{n}/')
            self.assertEqual(response.data, {'number': n, 'text': text})
            self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(self.client.get(self.detail + 'pages/4/').status_code, 404)
        self.assertEqual(self.client.delete(self.detail).status_code, 204)
        self.assertFalse(MaterialPage.objects.exists())
        self.assertFalse(StudyMaterial.objects.exists())

    def test_metadata_and_config(self):
        self.add()
        for bad in [{'question_count': 0}, {'question_count': 101}, {'kind': 'UNKNOWN'},
                    {'difficulty': 'UNKNOWN'}, {'marks_per_question': '4.71'}, {'marks_per_question': 0},
                    {'institution': 1}, {'creator': 1}, {'original': 'file'}, {'status': 'OTHER'}]:
            self.assertEqual(self.client.patch(self.detail, bad, format='json').status_code, 400)
        config = dict(subject='Math', topic='Series', question_count=8, kind='MULTIPLE',
                      difficulty='HARD', marks_per_question='2.50')
        self.assertEqual(self.client.patch(self.detail, config, format='json').status_code, 200)
        result = self.client.get(self.detail).data
        for key, value in config.items():
            self.assertEqual(result[key], value)
        payload = GenerationRequest.from_material(StudyMaterial.objects.get())
        self.assertEqual(payload.pages, ((1, 'Chapter one'), (3, 'Chapter three')))

    def test_unsupported_files(self):
        for data, reason in [(b'', 'empty'), (b'fake', 'valid PDF'), (b'%PDF-1.7 broken', 'damaged'),
                             (b'%PDF-1.7 broken %%EOF', 'damaged'), (pdf(''), 'Blank'),
                             (pdf('', scanned=True), 'scanned'), (pdf('Notes', locked=True), 'Password')]:
            with self.subTest(reason=reason):
                result = self.upload(data)
                self.assertEqual(result.status_code, 400)
                self.assertIn(reason, str(result.data))
        self.assertFalse(StudyMaterial.objects.exists())

    def test_file_limits(self):
        data = pdf('Notes')
        self.assertEqual(self.upload(data, name='notes.txt').status_code, 400)
        self.assertEqual(self.upload(data, mime='image/png').status_code, 400)
        self.assertEqual(self.upload(data + b' ' * MAX_BYTES).status_code, 400)
        self.assertEqual(self.upload(pdf(*([''] * 201))).status_code, 400)
        self.assertFalse(StudyMaterial.objects.exists())
        self.assertEqual(self.upload(data, name='Notes.PDF').data['status'], 'EXTRACTED')

    def test_isolation(self):
        self.add()
        self.client.credentials()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        other = Institution.objects.create(name='Other', code='OTH', contact_email='o@example.org')
        for name, school, role, status in [('peer', self.school, 'EXAMINER', 404),
                                          ('other', other, 'EXAMINER', 404),
                                          ('admin', None, 'ADMIN', 403),
                                          ('student', self.school, 'CANDIDATE', 403)]:
            self.auth(User.objects.create_user(username=name, institution=school, role=role))
            if role == 'EXAMINER':
                self.assertEqual(self.client.get(self.url).data, [])
            else:
                self.assertEqual(self.upload(pdf('Notes')).status_code, 403)
            self.assertEqual(self.client.get(self.detail).status_code, status)
            self.assertEqual(self.client.get(self.detail + 'pages/1/').status_code, status)
            self.assertEqual(self.client.patch(self.detail, {'topic': 'other'}, format='json').status_code, status)
            self.assertEqual(self.client.delete(self.detail).status_code, status)
        self.examiner.institution = other
        self.examiner.save()
        self.auth(self.examiner)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        other.is_active = False
        other.save()
        self.assertEqual(self.client.get(self.url).status_code, 401)

    @patch('examinations.materials.subprocess.run', side_effect=OSError)
    def test_worker_failure(self, run):
        self.assertEqual(self.upload(pdf('Notes')).status_code, 400)
        self.assertFalse(StudyMaterial.objects.exists())
