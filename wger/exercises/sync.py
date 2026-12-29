# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License

# Standard Library
import os

# Django
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files import File
from django.core.files.temp import NamedTemporaryFile

# Third Party
import requests

# wger
from wger.core.api.endpoints import (
    LANGUAGE_ENDPOINT,
    LICENSE_ENDPOINT,
)
from wger.core.models import (
    Language,
    License,
)
from wger.exercises.api.endpoints import (
    CATEGORY_ENDPOINT,
    DELETION_LOG_ENDPOINT,
    EQUIPMENT_ENDPOINT,
    EXERCISE_ENDPOINT,
    IMAGE_ENDPOINT,
    MUSCLE_ENDPOINT,
    VIDEO_ENDPOINT,
)
from wger.exercises.models import (
    Alias,
    DeletionLog,
    Equipment,
    Exercise,
    ExerciseCategory,
    ExerciseComment,
    ExerciseImage,
    ExerciseVideo,
    Muscle,
    Translation,
)
from wger.exercises.models.video import validate_video
from wger.manager.models import (
    SlotEntry,
    WorkoutLog,
)
from wger.utils.requests import (
    get_all_paginated,
    get_paginated,
    wger_headers,
    wger_request_timeout,
)
from wger.utils.url import make_uri


def sync_exercises(
    print_fn,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    """Synchronize the exercises from the remote server"""
    print_fn('*** Synchronizing exercises...')

    url = make_uri(EXERCISE_ENDPOINT, server_url=remote_url, query={'limit': 100})
    for data in get_paginated(url, headers=wger_headers()):
        uuid = data['uuid']
        created = data['created']
        license_id = data['license']['id']
        category_id = data['category']['id']
        license_author = data['license_author']
        equipment = [Equipment.objects.get(pk=i['id']) for i in data['equipment']]
        muscles = [Muscle.objects.get(pk=i['id']) for i in data['muscles']]
        muscles_sec = [Muscle.objects.get(pk=i['id']) for i in data['muscles_secondary']]

        exercise, exercise_created = Exercise.objects.update_or_create(
            uuid=uuid,
            defaults={
                'category_id': category_id,
                'created': created,
                'variation_group': data.get('variation_group'),
            },
        )
        print_fn(f'{"created" if exercise_created else "updated"} exercise {uuid}')

        exercise.muscles.set(muscles)
        exercise.muscles_secondary.set(muscles_sec)
        exercise.equipment.set(equipment)
        exercise.save()

        for translation_data in data['translations']:
            trans_uuid = translation_data['uuid']
            name = translation_data['name']
            description = translation_data['description']
            description_source = translation_data['description_source']
            language_id = translation_data['language']

            translation, translation_created = Translation.objects.update_or_create(
                uuid=trans_uuid,
                defaults={
                    'exercise': exercise,
                    'name': name,
                    'description': description,
                    'description_source': description_source,
                    'license_id': license_id,
                    'license_author': license_author,
                    'language_id': language_id,
                },
            )
            out = (
                f'- {"created" if translation_created else "updated"} translation '
                f'{translation.language.short_name} {trans_uuid} - {name}'
            )
            print_fn(out)

            for note in translation_data['notes']:
                ExerciseComment.objects.update_or_create(
                    uuid=note['uuid'],
                    defaults={
                        'uuid': note['uuid'],
                        'translation': translation,
                        'comment': note['comment'],
                    },
                )

            Alias.objects.filter(translation=translation).delete()
            for alias in translation_data['aliases']:
                Alias.objects.update_or_create(
                    uuid=alias['uuid'],
                    defaults={
                        'uuid': alias['uuid'],
                        'translation': translation,
                        'alias': alias['alias'],
                    },
                )

        print_fn('')

    print_fn(style_fn('done!\n'))


def sync_languages(
    print_fn,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    """Synchronize the languages from the remote server"""
    print_fn('*** Synchronizing languages...')
    headers = wger_headers()
    url = make_uri(LANGUAGE_ENDPOINT, server_url=remote_url)

    for data in get_all_paginated(url, headers=headers):
        short_name = data['short_name']
        full_name = data['full_name']
        full_name_en = data['full_name_en']

        language, created = Language.objects.update_or_create(
            short_name=short_name,
            defaults={'full_name': full_name, 'full_name_en': full_name_en},
        )

        if created:
            print_fn(f'Saved new language {full_name}')

    print_fn(style_fn('done!\n'))


def sync_licenses(
    print_fn,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    """Synchronize the licenses from the remote server"""
    print_fn('*** Synchronizing licenses...')
    url = make_uri(LICENSE_ENDPOINT, server_url=remote_url)

    for data in get_all_paginated(url, headers=wger_headers()):
        short_name = data['short_name']
        full_name = data['full_name']
        license_url = data['url']

        language, created = License.objects.update_or_create(
            short_name=short_name,
            defaults={'full_name': full_name, 'url': license_url},
        )

        if created:
            print_fn(f'Saved new license {full_name}')

    print_fn(style_fn('done!\n'))


def sync_categories(
    print_fn,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    """Synchronize the categories from the remote server"""

    print_fn('*** Synchronizing categories...')
    url = make_uri(CATEGORY_ENDPOINT, server_url=remote_url)

    for data in get_all_paginated(url, headers=wger_headers()):
        category_id = data['id']
        category_name = data['name']

        category, created = ExerciseCategory.objects.update_or_create(
            pk=category_id,
            defaults={'name': category_name},
        )

        if created:
            print_fn(f'Saved new category {category_name}')

    print_fn(style_fn('done!\n'))


def sync_muscles(
    print_fn,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    """Synchronize the muscles from the remote server"""

    print_fn('*** Synchronizing muscles...')
    url = make_uri(MUSCLE_ENDPOINT, server_url=remote_url)

    for data in get_all_paginated(url, headers=wger_headers()):
        muscle_id = data['id']
        muscle_name = data['name']
        muscle_is_front = data['is_front']
        muscle_name_en = data['name_en']
        muscle_url_main = data['image_url_main']
        muscle_url_secondary = data['image_url_secondary']

        muscle, created = Muscle.objects.update_or_create(
            pk=muscle_id,
            defaults={
                'name': muscle_name,
                'name_en': muscle_name_en,
                'is_front': muscle_is_front,
            },
        )

        if created:
            print_fn(f'Saved new muscle {muscle_name}. Save the corresponding images manually:')
            print_fn(f' - {remote_url}{muscle_url_main}')
            print_fn(f' - {remote_url}{muscle_url_secondary}')

    print_fn(style_fn('done!\n'))


def sync_equipment(
    print_fn,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    """Synchronize the equipment from the remote server"""
    print_fn('*** Synchronizing equipment...')

    url = make_uri(EQUIPMENT_ENDPOINT, server_url=remote_url)

    for data in get_all_paginated(url, headers=wger_headers()):
        equipment_id = data['id']
        equipment_name = data['name']

        equipment, created = Equipment.objects.update_or_create(
            pk=equipment_id,
            defaults={'name': equipment_name},
        )

        if created:
            print_fn(f'Saved new equipment {equipment_name}')

    print_fn(style_fn('done!\n'))


def _find_replacement(uuid: str, replacements: dict) -> Exercise | None:
    """Follow the replacements in the deletion log to the first exercise that exists locally"""
    seen = {uuid}
    while (uuid := replacements.get(uuid)) and uuid not in seen:
        exercise = Exercise.objects.filter(uuid=uuid).first()
        if exercise:
            return exercise
        seen.add(uuid)
    return None


def handle_deleted_entries(
    print_fn=None,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    if not print_fn:

        def print_fn(_):
            return None

    """Delete exercises that were removed on the server"""
    print_fn('*** Deleting exercise data that was removed on the server...')

    url = make_uri(DELETION_LOG_ENDPOINT, server_url=remote_url, query={'limit': 100})

    # Exercises first: the log also lists the translations of a deleted exercise,
    # an exercise that is kept would lose its name with them
    entries = sorted(
        get_all_paginated(url, headers=wger_headers()),
        key=lambda entry: entry['model_type'] != DeletionLog.MODEL_EXERCISE,
    )
    replacements = {
        entry['uuid']: entry['replaced_by']
        for entry in entries
        if entry['model_type'] == DeletionLog.MODEL_EXERCISE
    }
    kept_exercises = set()

    for data in entries:
        uuid = data['uuid']
        model_type = data['model_type']

        if model_type == DeletionLog.MODEL_EXERCISE:
            try:
                old_exercise = Exercise.objects.get(uuid=uuid)
                obj_replaced = _find_replacement(uuid, replacements)

                # Count the references before they are repointed, so we can
                # report how many were moved to the replacement
                nr_slot_entries = SlotEntry.objects.filter(exercise=old_exercise).count()
                nr_logs = WorkoutLog.objects.filter(exercise=old_exercise).count()

                if not obj_replaced and (nr_slot_entries or nr_logs):
                    kept_exercises.add(old_exercise.pk)
                    print_fn(
                        f'Kept exercise {uuid}: no replacement, but still used in '
                        f'{nr_slot_entries} routines and {nr_logs} workout logs'
                    )
                    continue

                # Let the model repoint the references in routines and logs to
                # the replacement (and reset the affected routine caches) before
                # deleting, so that user data is not lost on this instance
                old_exercise.delete(replace_by=obj_replaced.uuid if obj_replaced else None)

                replaced_by_info = f' (replaced by {obj_replaced.uuid})' if obj_replaced else ''
                print_fn(f'Deleted exercise {uuid}{replaced_by_info}')
                if nr_slot_entries:
                    print_fn(f'- replaced in {nr_slot_entries} routines')
                if nr_logs:
                    print_fn(f'- replaced in {nr_logs} workout logs')
            except Exercise.DoesNotExist:
                pass

        elif model_type == DeletionLog.MODEL_TRANSLATION:
            try:
                obj = Translation.objects.get(uuid=uuid)
                if obj.exercise_id in kept_exercises:
                    continue
                obj.delete()
                print_fn(f'Deleted translation {uuid} ({data["comment"]})')
            except Translation.DoesNotExist:
                pass

        elif model_type == DeletionLog.MODEL_IMAGE:
            try:
                obj = ExerciseImage.objects.get(uuid=uuid)
                obj.delete()
                print_fn(f'Deleted image {uuid}')
            except ExerciseImage.DoesNotExist:
                pass

        elif model_type == DeletionLog.MODEL_VIDEO:
            try:
                obj = ExerciseVideo.objects.get(uuid=uuid)
                obj.delete()
                print_fn(f'Deleted video {uuid}')
            except ExerciseVideo.DoesNotExist:
                pass


def download_exercise_images(
    print_fn=lambda x: x,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    headers = wger_headers()
    url = make_uri(IMAGE_ENDPOINT, server_url=remote_url)

    print_fn('*** Processing images ***')

    # 2023-04-21: Delete all images that have no associated image files
    #
    # This is a temporary fix necessary because we had a bug in this sync
    # script that downloaded the image files and created image entries in the
    # database, but didn't connect them. This deletes the image entries so
    # that they can be re-downloaded (the dangling files are still there, though).
    deleted, rows = ExerciseImage.objects.filter(image='').delete()
    if deleted:
        print_fn(f'Deleted {deleted} images without associated image files')

    for image_data in get_paginated(url, headers=headers):
        image_uuid = image_data['uuid']

        print_fn(f'Processing image {image_uuid}')

        try:
            exercise = Exercise.objects.get(uuid=image_data['exercise_uuid'])
        except Exercise.DoesNotExist:
            print_fn('    Remote exercise not found in local DB, skipping...')
            continue

        try:
            image = ExerciseImage.objects.get(uuid=image_uuid)
            print_fn('    Image already present locally, updating fields...')
            image.exercise = exercise
            image.is_main = image_data['is_main']
            image.style = image_data['style']
            image.license_id = image_data['license']
            image.license_title = image_data['license_title']
            image.license_object_url = image_data['license_object_url']
            image.license_author = image_data['license_author']
            image.license_author_url = image_data['license_author_url']
            image.license_derivative_source_url = image_data['license_derivative_source_url']
            image.save()
        except ExerciseImage.DoesNotExist:
            print_fn('    Image not found in local DB, creating now...')
            retrieved_image = requests.get(
                image_data['image'], headers=headers, timeout=wger_request_timeout()
            )
            try:
                ExerciseImage.from_json(exercise, retrieved_image, image_data)
            except ValidationError as e:
                print_fn(style_fn(f'    invalid image, skipping: {"; ".join(e.messages)}'))
                continue

        print_fn(style_fn('    successfully saved'))


def download_exercise_videos(
    print_fn,
    remote_url=settings.WGER_SETTINGS['WGER_INSTANCE'],
    style_fn=lambda x: x,
):
    headers = wger_headers()
    url = make_uri(VIDEO_ENDPOINT, server_url=remote_url)

    print_fn('*** Processing videos ***')

    for video_data in get_paginated(url, headers=headers):
        video_uuid = video_data['uuid']
        print_fn(f'Processing video {video_uuid}')

        try:
            exercise = Exercise.objects.get(uuid=video_data['exercise_uuid'])
        except Exercise.DoesNotExist:
            print_fn('    Remote exercise not found in local DB, skipping...')
            continue

        try:
            ExerciseVideo.objects.get(uuid=video_uuid)
            print_fn('    Video already present locally, skipping...')
            continue
        except ExerciseVideo.DoesNotExist:
            print_fn('    Video not found in local DB, creating now...')
            video = ExerciseVideo()
            video.exercise = exercise
            video.uuid = video_uuid
            video.is_main = video_data['is_main']
            video.license_id = video_data['license']
            video.license_author = video_data['license_author']
            video.size = video_data['size']
            video.width = video_data['width']
            video.height = video_data['height']
            video.codec = video_data['codec']
            video.codec_long = video_data['codec_long']
            video.duration = video_data['duration']

        # Save the downloaded video
        # http://stackoverflow.com/questions/1308386/programmatically-saving-image-to-
        retrieved_video = requests.get(
            video_data['video'], headers=headers, timeout=wger_request_timeout()
        )

        # Temporary files on Windows don't support the delete attribute
        if os.name == 'nt':
            img_temp = NamedTemporaryFile()
        else:
            img_temp = NamedTemporaryFile(delete=True)
        img_temp.write(retrieved_video.content)
        img_temp.flush()

        # Validate file, the extension check needs the remote name
        video_file = File(img_temp, name=os.path.basename(video_data['video']))
        try:
            validate_video(video_file)
        except ValidationError as e:
            print_fn(style_fn(f'    invalid video, skipping: {"; ".join(e.messages)}'))
            continue

        video.video.save(video_file.name, video_file)
        video.save()
        print_fn(style_fn('    saved successfully'))
