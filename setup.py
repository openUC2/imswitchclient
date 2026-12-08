#!/usr/bin/env python

"""The setup script."""

import re

from setuptools import setup, find_packages

# The release workflow rewrites the version line of the package by find-and-replace (it
# matches that line's text in every file, so this pattern must not contain it literally).
with open('imswitchclient/__init__.py') as f:
    version = re.search(r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", f.read(), re.M).group(1)

requirements = ["requests", "Pillow", "numpy", "python-socketio", "msgpack"]

# OpenCV: imswitchclient.smart needs it; the MJPEG stream uses it when installed.
# Any OpenCV build provides cv2, so a headless one already installed is fine too.
extras = {
    "smart": ["opencv-python"],
    "docs": ["mkdocs-material", "mkdocstrings[python]"],
    "test": ["pytest"],
}
extras["all"] = list(extras["smart"])

test_requirements = [ ]

setup(
    author="Benedict Diederich",
    author_email='benedictdied@gmail.com',
    python_requires='>=3.9',
    classifiers=[
        'Development Status :: 4 - Beta',
        'Intended Audience :: Science/Research',
        'License :: OSI Approved :: MIT License',
        'Natural Language :: English',
        'Programming Language :: Python :: 3',
        'Topic :: Scientific/Engineering :: Image Recognition',
    ],
    description="This is a package that connects ImSwitch's REST API to the rest of the world (e.g. jupyter lab)",
    install_requires=requirements,
    extras_require=extras,
    license="MIT license",
    long_description=open('README.md').read(),
    long_description_content_type='text/markdown',
    include_package_data=True,
    keywords='imswitchclient',
    name='imswitchclient',
    packages=find_packages(include=['imswitchclient', 'imswitchclient.*']),
    test_suite='tests',
    tests_require=test_requirements,
    url='https://github.com/openuc2/imswitchclient',
    project_urls={
        'Documentation': 'https://openuc2.github.io/imswitchclient/',
        'Source': 'https://github.com/openuc2/imswitchclient',
    },
    version=version,
    zip_safe=False,
)
