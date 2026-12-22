import os

from setuptools import setup

HERE = os.path.dirname(os.path.abspath(__file__))


def read(name):
    with open(os.path.join(HERE, name), 'r', encoding='utf-8') as handle:
        return handle.read()


VERSION = read(os.path.join('bowline_language', 'VERSION')).strip()

setup(
    name='bowline-language',
    version=VERSION,
    description='Bowline: a small language that refuses to guess. Type it in a terminal and it runs on your computer.',
    long_description=read('README.md'),
    long_description_content_type='text/markdown',
    author='Da7e',
    license='MIT',
    keywords='bowline,language,interpreter,terminal,shell',
    project_urls={
        'Homepage': 'https://bowline.pages.dev',
        'Source': 'https://github.com/Seif796/bowline',
        'Marketplace': 'https://marketplace.visualstudio.com/items?itemName=Da7e.sofa-knot',
    },
    packages=['bowline_language'],
    package_data={'bowline_language': ['VERSION', 'package.json', 'bowline_icon.ico',
                              'examples/*.bow']},
    include_package_data=True,
    python_requires='>=3.6',
    entry_points={'console_scripts': ['bowline = bowline_language.cli:main']},
    classifiers=[
        'Programming Language :: Python :: 3',
        'License :: OSI Approved :: MIT License',
        'Environment :: Console',
        'Operating System :: OS Independent',
        'Topic :: Software Development :: Interpreters',
    ],
)
