from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone

from .models import Kudos, User
from .services import Problem, send


class Workflow(TransactionTestCase):
    def setUp(self):
        self.a, self.b, self.c = [
            User.objects.create(username=n, first_name=n) for n in "abc"
        ]
        self.client.force_login(self.a)

    def payload(self, msg="Thanks", to=None):
        return dict(
            message=msg, recipient_id=(to or self.b).pk, request_id=str(uuid4())
        )

    def test_validation(self):
        self.c.is_active = False
        self.c.save()
        for data in [
            self.payload(" "),
            self.payload("x" * 501),
            self.payload(to=self.a),
            self.payload(to=self.c),
        ]:
            with self.assertRaises(Problem):
                send(self.a, data)
        send(self.a, self.payload("🙂" * 500))

    def test_race(self):
        data = self.payload()

        def attempt(_):
            try:
                return send(self.a, data)[1]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, range(2))), [200, 201])
        self.assertEqual(Kudos.objects.count(), 1)

    def test_limits(self):
        send(self.a, self.payload())
        send(self.a, self.payload(to=self.c))
        with self.assertRaises(Problem):
            send(self.a, self.payload())
        for n in "123":
            send(self.a, self.payload(n))
        with self.assertRaises(Problem) as error:
            send(self.a, self.payload("4"))
        self.assertEqual(error.exception.status, 429)
        Kudos.objects.update(created_at=timezone.now() - timedelta(seconds=60))
        send(self.a, self.payload("4"))

    def test_feed(self):
        Kudos.objects.bulk_create(
            [
                Kudos(
                    sender=self.a, recipient=self.b, message=str(n), request_id=uuid4()
                )
                for n in range(23)
            ]
        )
        Kudos.objects.update(created_at=timezone.now())
        url = "/api/kudos"
        first = self.client.get(url).json()
        self.assertEqual(len(first["items"]), 20)
        Kudos.objects.filter(message="0").update(is_visible=False)
        Kudos.objects.create(
            sender=self.b, recipient=self.a, message="new", request_id=uuid4()
        )
        rest = self.client.get(url, {"cursor": first["next_cursor"]}).json()
        self.assertEqual([p["message"] for p in rest["items"]], ["2", "1"])
        self.assertEqual(self.client.get(url, {"cursor": "bad"}).status_code, 400)
        self.assertEqual(len(self.client.get("/api/colleagues").json()["items"]), 2)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 401)

    def test_moderation(self):
        from unittest.mock import patch

        from .services import moderate

        pk, _ = send(self.a, self.payload())
        data = dict(action="hide", reason="Review", expected_event_id=None)
        url = f"/api/moderation/{pk}"
        self.assertEqual(
            self.client.post(url, data, content_type="application/json").status_code,
            403,
        )
        self.c.is_superuser = True
        self.c.save()
        with patch(
            "kudos.services.ModerationEvent.objects.create", side_effect=RuntimeError
        ):
            with self.assertRaises(RuntimeError):
                moderate(self.c, pk, data)
        post = Kudos.objects.get(pk=pk)
        self.assertTrue(post.is_visible)
        self.client.force_login(self.c)
        for action, status in [
            ("hide", "hidden"),
            ("restore", "visible"),
            ("delete", "deleted"),
        ]:
            data["action"] = action
            self.assertEqual(
                self.client.post(url, data, content_type="application/json").json()[
                    "status"
                ],
                status,
            )
            self.assertEqual(
                self.client.post(
                    url, data, content_type="application/json"
                ).status_code,
                409,
            )
            data["expected_event_id"] = post.events.last().pk
            items = self.client.get("/api/kudos").json()["items"]
            self.assertEqual(bool(items), status == "visible")
            self.assertNotIn("events", str(items))
        post.refresh_from_db()
        self.assertIsNone(post.message)
        self.assertEqual(post.events.count(), 3)

    def test_request_contract(self):
        from django.test import Client

        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.a)
        url = "/api/kudos"
        data = self.payload()
        self.assertEqual(
            csrf.post(url, data, content_type="application/json").status_code, 403
        )

        def submit(payload):
            return self.client.post(url, payload, content_type="application/json")

        self.assertEqual(submit(data).status_code, 201)
        self.assertEqual(submit(data).status_code, 200)
        self.assertEqual(submit(dict(data, message="changed")).status_code, 409)
        self.assertEqual(submit(dict(data, request_id="bad")).status_code, 400)
        self.assertEqual(self.client.get("/api/moderation").status_code, 403)
        self.client.post("/logout")
        self.assertEqual(self.client.get(url).status_code, 401)
