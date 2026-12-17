import time
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from core import emojis, executor, listener
from core.models import Chat, Job, Trigger
from dashboard.forms import JobForm


class EmojiTests(TestCase):
    def test_render_and_single(self):
        self.assertEqual(emojis.render("Hi :wave: :tada: um 10:30:00 :)"), "Hi 👋 🎉 um 10:30:00 :)")
        self.assertEqual(emojis.render(":unknown_thing:"), ":unknown_thing:")
        self.assertEqual(emojis.single(":thumbs_up:"), "👍")
        self.assertEqual(emojis.single(" ❤️ "), "❤️")
        self.assertIsNone(emojis.single("👍👍"))
        self.assertIsNone(emojis.single("ok"))

    def test_form_validates_react_emoji(self):
        base = {"name": "J", "job_type": "simple", "message_template": "x"}
        self.assertTrue(JobForm({**base, "react_emoji": ":+1:"}).is_valid())
        form = JobForm({**base, "react_emoji": "yes"})
        self.assertFalse(form.is_valid())
        self.assertIn("react_emoji", form.errors)


class TriggerActionTests(TestCase):
    def setUp(self):
        self.group = Chat.objects.create(chat_type="group", identifier="g1", name="G")
        self.ts = int(time.time() * 1000)
        self.ctx = {"sender": "+49111", "message": "ping", "group": "g1",
                    "timestamp": self.ts, "conversation": "g1"}
        patcher = mock.patch("core.executor.SignalClient")
        self.client = patcher.start().return_value
        self.addCleanup(patcher.stop)

    def run_job(self, ctx=None, **fields):
        job = Job.objects.create(name="Echo", job_type="simple", **fields)
        executor.execute_job_sync(job.id, trigger_context=self.ctx if ctx is None else ctx)
        return job.executions.get()

    def test_quote_reply_with_emoji_shortcode(self):
        ex = self.run_job(message_template="pong :ping_pong:", quote_trigger=True, reply_to_trigger_chat=True)
        self.assertEqual(ex.status, "success", ex.error_message)
        self.client.send_group_quote.assert_called_once_with("g1", "pong 🏓", self.ts, "+49111")
        self.client.send_to_chat.assert_not_called()  # the trigger chat isn't sent to twice

    def test_reaction_only(self):
        ex = self.run_job(message_template="", react_emoji=":thumbs_up:")
        self.assertEqual(ex.status, "success", ex.error_message)
        self.client.send_group_reaction.assert_called_once_with("g1", "👍", "+49111", self.ts)
        self.client.send_to_chat.assert_not_called()

    def test_dm_reaction_and_reply_go_to_the_conversation(self):
        # Own message sent from the linked phone to someone else: react/reply in that DM.
        ctx = {"sender": "+49me", "group": None, "timestamp": self.ts, "conversation": "+49friend"}
        self.run_job(ctx, message_template="pong", quote_trigger=True, react_emoji="👀")
        self.client.send_reaction.assert_called_once_with("+49friend", "👀", "+49me", self.ts)
        self.client.send_quote.assert_called_once_with("+49friend", "pong", self.ts, "+49me")

    def test_failed_reaction_does_not_fail_job(self):
        self.client.send_group_reaction.side_effect = RuntimeError("boom")
        ex = self.run_job(message_template="pong", react_emoji="👍", reply_to_trigger_chat=True)
        self.assertEqual(ex.status, "success", ex.error_message)
        self.client.send_to_chat.assert_called_once()

    def test_cron_run_without_trigger_message_sends_normally(self):
        job = Job.objects.create(name="J", job_type="simple", message_template="hi :tada:",
                                 quote_trigger=True, react_emoji="👍")
        job.target_chats.add(self.group)
        executor.execute_job_sync(job.id)
        self.client.send_to_chat.assert_called_once_with(self.group, "hi 🎉")
        self.client.send_group_reaction.assert_not_called()
        self.client.send_group_quote.assert_not_called()

    def test_listener_passes_conversation_for_sync_messages(self):
        job = Job.objects.create(name="Echo", job_type="simple", message_template="pong")
        Trigger.objects.create(job=job, trigger_type="message", pattern="^ping$")
        env = {"sourceNumber": "+49me", "syncMessage": {"sentMessage": {
            "message": "ping", "destinationNumber": "+49friend", "timestamp": self.ts}}}
        with mock.patch("core.listener.execute_job") as ex:
            listener._handle_notification({"params": {"envelope": env}})
        self.assertEqual(ex.call_args.kwargs["trigger_context"]["conversation"], "+49friend")


@override_settings(DASHBOARD_REQUIRE_LOGIN=True)
class JobFormPageTests(TestCase):
    def test_form_shows_emoji_picker_and_saves(self):
        User.objects.create_superuser("admin", password="pw")
        self.client.login(username="admin", password="pw")
        r = self.client.get("/jobs/new/")
        self.assertContains(r, "emoji-picker")
        self.assertContains(r, "Reply to trigger message")
        r = self.client.post("/jobs/new/", {
            "name": "Echo", "job_type": "simple", "message_template": "pong :tada:",
            "quote_trigger": "on", "react_emoji": ":+1:",
            "triggers-TOTAL_FORMS": "1", "triggers-INITIAL_FORMS": "0",
            "triggers-0-trigger_type": "message", "triggers-0-pattern": "^ping$",
        })
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        job = Job.objects.get(name="Echo")
        self.assertTrue(job.quote_trigger)
        self.assertEqual(job.react_emoji, ":+1:")


@override_settings(DASHBOARD_REQUIRE_LOGIN=True)
class EmojiCatalogTests(TestCase):
    def test_catalog_served_and_grouped(self):
        User.objects.create_superuser("admin", password="pw")
        self.client.login(username="admin", password="pw")
        groups = self.client.get("/emojis.json").json()
        self.assertEqual(groups[0][0], "Smileys & Emotion")
        flat = {e: code for _, items in groups for e, _name, code in items}
        self.assertEqual(flat["👍"], ":thumbsup:")
        self.assertGreater(len(flat), 1500)
        self.assertContains(self.client.get("/jobs/new/"), "emoji-dialog")


class DmWelcomeTests(TestCase):
    def setUp(self):
        from core.models import SignalAccount
        SignalAccount.objects.create(phone_number="+49bot", linked=True)
        self.job = Job.objects.create(name="Welcome", job_type="script", script_path="dm_welcome.py",
                                      config_json={"message": "Servus :wave:"})
        patcher = mock.patch("core.executor.SignalClient")
        self.client = patcher.start().return_value
        self.addCleanup(patcher.stop)

    def dm(self, sender, group=None, conversation=None):
        executor.execute_job_sync(self.job.id, trigger_context={
            "sender": sender, "group": group, "timestamp": 1,
            "conversation": group or conversation or sender})

    def test_only_once_per_person_and_only_dms(self):
        self.dm("+49111")
        self.dm("+49111")
        self.dm("+49222", group="g1")       # group message
        self.dm("+49bot")                    # own message
        self.dm("+49bot", conversation="+49333")  # own message from a linked device
        self.client.send.assert_called_once_with("+49111", "Servus 👋")
        self.assertEqual(self.job.executions.filter(status="success").count(), 5)

    def test_failed_send_is_retried_next_time(self):
        self.client.send.side_effect = [RuntimeError("down"), None]
        self.dm("+49111")
        self.dm("+49111")
        self.assertEqual(self.client.send.call_count, 2)
        self.assertEqual(self.job.executions.filter(status="failed").count(), 1)


class DmWelcomeKeywordTests(DmWelcomeTests):
    def setUp(self):
        super().setUp()
        self.job.config_json["keywords"] = ["wie"]
        self.job.save()

    def say(self, text, group=None):
        executor.execute_job_sync(self.job.id, trigger_context={
            "sender": "+49111", "group": group, "timestamp": 1, "message": text,
            "conversation": group or "+49111"})

    def test_keyword_resends_case_insensitive_standalone_only(self):
        self.say("hallo")                     # first DM: welcome
        self.say("hallo nochmal")             # already welcomed: nothing
        self.say("Wie funktioniert das?")     # keyword: again
        self.say("WIE")                       # keyword: again
        self.say("wieso? sowie, wiener")      # not stand-alone: nothing
        self.say("wie", group="g1")           # groups: never
        self.assertEqual(self.client.send.call_count, 3)
