"""Django 4.2's test client copies template contexts with super().__copy__(), which
fails on Python 3.14. This is the fix later Django versions ship; it's applied in
test settings only (normal page rendering never copies contexts this way).
"""
from copy import copy

from django.template import context


def _base_context_copy(self):
    duplicate = context.BaseContext()
    duplicate.__class__ = self.__class__
    duplicate.__dict__ = copy(self.__dict__)
    duplicate.dicts = self.dicts[:]
    return duplicate


def apply():
    context.BaseContext.__copy__ = _base_context_copy
