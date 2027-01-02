from datetime import timedelta
from uuid import uuid4

from rest_framework.test import APITestCase

from examinations.models import Attempt, Examination
from examinations.test_attempts import AttemptFixture
from .models import ProctoringEvent


class EventTests(AttemptFixture, APITestCase):
    def setUp(self):
        super().setUp()
        Examination.objects.update(webcam_monitoring=True)
        self.event = dict(client_id=str(uuid4()), kind='NO_FACE', metadata={'faces': 0},
                          started_at=self.now.isoformat(), ended_at=(self.now + timedelta(seconds=5)).isoformat())

    def ready(self):
        response = self.client.post(self.path + 'attempt/', dict(confirm=True, camera_ready=True), format='json')
        self.assertTrue(response.data['webcam_monitoring'])
        self.now += timedelta(seconds=10)

    def send(self, **changes):
        return self.client.post(self.path + 'events/', {**self.event, **changes}, format='json').status_code

    def test_gate_and_disabled(self):
        self.assertEqual(self.client.get(self.path + 'attempt/').data['status'], 'READINESS')
        self.assertEqual(self.start().status_code, 400)
        self.assertFalse(Attempt.objects.exists())
        self.assertEqual(self.send(), 404)
        Examination.objects.update(webcam_monitoring=False)
        self.assertEqual(self.start().status_code, 200)
        self.assertEqual(self.send(), 403)

    def test_retry_extension_cooldown_and_review(self):
        self.ready()
        self.assertEqual(self.send(), 204)
        self.assertEqual(self.send(ended_at=self.now.isoformat()), 204)
        self.assertEqual(self.send(), 204)
        self.assertEqual(self.send(client_id=str(uuid4())), 204)
        self.assertEqual(ProctoringEvent.objects.get().duration_ms, 10000)
        self.assertEqual(self.send(kind='CAMERA', metadata={}, client_id=str(uuid4())), 204)
        attempt = Attempt.objects.get()
        self.assertEqual(self.save(submit=True, revision=0).status_code, 200)
        self.assertEqual(self.send(), 403)
        path = self.url + f'performance/{attempt.pk}/'
        self.assertEqual(self.client.get(path).status_code, 403)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.client.force_authenticate(self.owner)
        events = self.client.get(path).data['monitoring']
        self.assertEqual([e['technical'] for e in events], [False, True])

    def test_head_reports(self):
        self.ready()
        self.assertEqual(self.send(kind='DEVIATION', metadata={'yaw': 0, 'pitch': 5}), 400)
        self.assertEqual(self.send(kind='DEVIATION', metadata={'yaw': -31, 'pitch': 5}), 204)
        self.assertEqual(self.send(kind='REPEATED', client_id=str(uuid4()), metadata={'turns': 3}), 204)
        self.assertEqual(ProctoringEvent.objects.filter(technical=False).count(), 2)

    def test_validation_and_access(self):
        self.ready()
        for changes in [dict(metadata={'image': 'invalid'}), dict(kind='INVALID'), dict(confidence=2),
                        dict(metadata={'faces': False}), dict(technical=True),
                        dict(ended_at=(self.now + timedelta(minutes=1)).isoformat()),
                        dict(started_at=(self.now - timedelta(minutes=1)).isoformat()),
                        dict(started_at=self.now.isoformat())]:
            self.assertEqual(self.send(**changes), 400)
        self.client.force_authenticate(self.people[1].user)
        self.assertEqual(self.send(), 404)
        self.client.force_authenticate(self.people[0].user)
        self.now = Attempt.objects.get().deadline
        self.assertEqual(self.send(), 403)
        self.assertFalse(ProctoringEvent.objects.exists())
