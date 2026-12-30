import json


class Progress:
    def __init__(self, raw=""):
        try:
            data = json.loads(raw or "{}")
        except ValueError:
            data = {}
        self.data = data if isinstance(data, dict) else {}

    def _get(self, lesson_id):
        value = self.data.get(lesson_id)
        return value if isinstance(value, dict) else {}

    def step(self, lesson_id, count):
        value = self._get(lesson_id).get("step", 0)
        return value if isinstance(value, int) and 0 <= value < count else 0

    def language(self, lesson_id):
        value = self._get(lesson_id).get("language")
        return value if value in ("en", "tr") else ""

    def finished(self, lesson_id):
        return bool(self._get(lesson_id).get("finished"))

    def started(self, lesson_id):
        return bool(self.language(lesson_id)) and bool(self._get(lesson_id).get("open"))

    def begin(self, lesson_id, language):
        self.data[lesson_id] = {
            "step": 0, "language": language, "open": True, "finished": self.finished(lesson_id)}

    def move(self, lesson_id, step):
        self.data.setdefault(lesson_id, {})["step"] = step

    def finish(self, lesson_id):
        self.data.setdefault(lesson_id, {}).update(step=0, open=False, finished=True)

    def spend(self, lesson_id, seconds):
        value = self.data.setdefault(lesson_id, {})
        value["seconds"] = round(self.seconds(lesson_id) + seconds, 1)

    def seconds(self, lesson_id):
        value = self._get(lesson_id).get("seconds", 0)
        return value if isinstance(value, (int, float)) and value > 0 else 0

    def dump(self):
        return json.dumps(self.data, sort_keys=True)
