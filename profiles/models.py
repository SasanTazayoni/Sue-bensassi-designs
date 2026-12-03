from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver


class UserProfile(models.Model):
    """
    A user profile model for maintaining default delivery information
    and order history.
    """

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    default_phone_number = models.CharField(
        max_length=20, null=True, blank=True
    )
    default_street_address1 = models.CharField(
        max_length=80, null=True, blank=True
    )
    default_street_address2 = models.CharField(
        max_length=80, null=True, blank=True
    )
    default_town_or_city = models.CharField(
        max_length=40, null=True, blank=True
    )
    default_county = models.CharField(max_length=80, null=True, blank=True)
    default_postcode = models.CharField(max_length=20, null=True, blank=True)

    def __str__(self):
        return self.user.username

    @classmethod
    def for_user(cls, user):
        """
        Return the user's profile, creating it if it's missing (accounts
        made before the profiles app, or by loaddata/createsuperuser
        imports, have none).
        """
        return cls.objects.get_or_create(user=user)[0]


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """
    Give each new user a profile. Only on create: the old version also
    re-saved the profile on every User save (including the last_login
    update at each login), which was a wasted write and crashed logins
    for users without a profile.
    """

    if created:
        UserProfile.objects.get_or_create(user=instance)
