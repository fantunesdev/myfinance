"""Per-import limits; reads and outbound predictions share one deadline."""

import time
from django.conf import settings
from django.core.exceptions import ValidationError


class ImportBudget:
    def __init__(self):
        defaults = {'MAX_BYTES': 5 * 1024 * 1024, 'MAX_ROWS': 1000, 'MAX_PREDICTIONS': 100, 'TIMEOUT_SECONDS': 20}
        for name, default in defaults.items():
            value = int(getattr(settings, 'IMPORT_' + name, default))
            if value <= 0:
                raise ValidationError('Os limites de importação devem ser positivos.')
            setattr(self, name.lower(), value)
        self.deadline = time.monotonic() + self.timeout_seconds
        self.predictions = 0

    def check(self):
        if time.monotonic() >= self.deadline:
            raise ValidationError('A importação excedeu o tempo permitido. Divida o arquivo em partes menores.')

    def read(self, file):
        self.check()
        if getattr(file, 'size', 0) > self.max_bytes:
            raise ValidationError('O arquivo excede o tamanho permitido para importação.')
        content = file.read(self.max_bytes + 1)
        if len(content) > self.max_bytes:
            raise ValidationError('O arquivo excede o tamanho permitido para importação.')
        self.check()
        return content

    def allow_predictions(self, count=2):
        self.check()
        if self.predictions + count > self.max_predictions:
            return False
        self.predictions += count
        return True
