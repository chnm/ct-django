import re
from itertools import zip_longest

from django.db import models
from django.utils.safestring import mark_safe
from modelcluster.contrib.taggit import ClusterTaggableManager
from modelcluster.fields import ParentalKey, ParentalManyToManyField
from taggit.models import TaggedItemBase
from wagtail.admin.panels import FieldPanel, InlinePanel, MultiFieldPanel
from wagtail.fields import RichTextField
from wagtail.models import Orderable, Page
from wagtail.rich_text import expand_db_html
from wagtail.search import index
from wagtail.snippets.models import register_snippet

from catalog.timeline import PHASES


class GeneralPage(Page):
    # LAYOUTS_CHOICES = [
    #     ("one_column", "One Column"),
    #     ("two_column", "Two Column"),
    #     ("three_column", "Three Column"),
    #     ("five_column", "Five Column"),
    # ]
    body = RichTextField(blank=True, help_text="General site pages.")
    sidebar = RichTextField(blank=True, help_text="Sidebar content for the page.")
    # layout = models.CharField(
    #     max_length=11,
    #     choices=LAYOUTS_CHOICES,
    #     default="one_column",
    #     help_text="Select the layout for this page.",
    # )

    search_fields = Page.search_fields + [
        index.SearchField("body"),
        index.SearchField("sidebar"),
    ]

    content_panels = Page.content_panels + [
        # FieldPanel("layout"),
        FieldPanel("body"),
        FieldPanel("sidebar"),
    ]


class GeneralPageThreeColumn(Page):
    column_one = RichTextField(blank=True, help_text="Column one content.")
    column_two = RichTextField(blank=True, help_text="Column two content.")
    column_three = RichTextField(blank=True, help_text="Column three content.")

    search_fields = Page.search_fields + [
        index.SearchField("column_one"),
        index.SearchField("column_two"),
        index.SearchField("column_three"),
    ]

    content_panels = Page.content_panels + [
        FieldPanel("column_one"),
        FieldPanel("column_two"),
        FieldPanel("column_three"),
    ]

    def grid_cells(self):
        """The columns split at their horizontal rules, row by row, so one grid lines up each
        row (e.g. team members) across columns. A column with no rules is a single cell."""
        columns = [
            [
                mark_safe(chunk)
                for chunk in re.split(r"<hr\s*/?>", expand_db_html(text or ""))
                if re.sub(r"<p[^>]*>\s*</p>|\s", "", chunk)  # skip empty paragraphs
            ]
            for text in (self.column_one, self.column_two, self.column_three)
        ]
        return [cell for row in zip_longest(*columns, fillvalue="") for cell in row]


class ExhibitHome(Page):
    image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=False,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Exhibit landing page with full screen image",
    )
    image_caption = models.CharField(
        max_length=500,
        blank=True,
        help_text="Caption for the exhibit landing page image.",
        verbose_name="Image caption",
    )
    hero_text = models.TextField(
        blank=True,
        max_length=355,
        help_text="An introduction to the exhibit.",
        verbose_name="Entry button text",
    )
    hero_cta = models.CharField(
        max_length=255,
        blank=True,
        help_text="Entry text for the exhibit landing page.",
        verbose_name="Enter the exhibit text",
    )
    hero_cta_link = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Link to a page or external URL.",
        verbose_name="Call to Action Link",
    )
    exhibit_display_order = models.IntegerField(
        blank=False, help_text="What order should the exhibit be displayed in?"
    )
    citation_text = models.TextField(
        blank=True,
        help_text="Citation information for the exhibit.",
        verbose_name="Citation",
    )
    next_page = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Link to the next page in the exhibit.",
    )
    previous_page = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Link to the previous page in the exhibit.",
    )
    is_chapter_intro_page = models.BooleanField(
        default=False,
        help_text="Is this the first page of a chapter? If checked, yes.",
    )

    body = RichTextField(
        blank=True, help_text="Optional additional text for the exhibit landing page."
    )
    tags = ClusterTaggableManager(through="ExhibitHomeTag", blank=True)

    search_fields = Page.search_fields + [
        index.SearchField("body"),
    ]

    content_panels = Page.content_panels + [
        MultiFieldPanel(
            [
                FieldPanel("image"),
                FieldPanel("image_caption"),
                FieldPanel("hero_text"),
                # FieldPanel("hero_cta"),
                # FieldPanel("hero_cta_link"),
                FieldPanel("exhibit_display_order"),
                FieldPanel("citation_text"),
                # FieldPanel("tags"),
            ],
            heading="Introductory content",
        ),
        FieldPanel("body"),
        FieldPanel("next_page"),
        FieldPanel("previous_page"),
        FieldPanel("is_chapter_intro_page"),
    ]

    def get_context(self, request, *args, **kwargs):
        from exhibits.reader import reader_for

        context = super().get_context(request, *args, **kwargs)
        context["reader"] = reader_for(self)
        return context


class ExhibitPage(Page):
    LAYOUT_CHOICES = [
        ("left_image_one_third", "Left Image, One Third"),
        ("right_image_one_third", "Right Image, One Third"),
        ("left_image_two_thirds", "Left Image, Two Thirds"),
        ("right_image_two_thirds", "Right Image, Two Thirds"),
        ("three_column_images_left", "Three Column, Images on Left"),
        ("three_column_images_right", "Three Column, Images on Right"),
        ("half_and_half", "Half and Half"),
        ("full_screen", "Full Screen"),
        ("wide_image", "Wide Image"),
    ]

    layout = models.CharField(
        max_length=25,
        choices=LAYOUT_CHOICES,
        default="left_image_one_third",
        help_text="Select the layout for this exhibit page.",
    )
    phase = models.CharField(
        max_length=2,
        blank=True,
        choices=[(code, p.label) for code, p in PHASES.items()],
        help_text="Tints this section's eyebrow: Production, Trade & Distribution, or Consumption.",
    )
    display_title = models.BooleanField(
        default=True,
        help_text="Display the title on the page or not. Checked means yes.",
    )
    image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Image for the exhibit page.",
    )
    image_caption = models.CharField(
        max_length=500,
        blank=True,
        help_text="Use this field for single column or two-column layouts.",
        verbose_name="Image caption",
    )
    image_zoomable = models.BooleanField(
        default=False,
        verbose_name="Enable zoom for image",
        help_text="Check this box if you want the image to be zoomable.",
    )
    image_first_column = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="First image for three-column layouts.",
    )
    image_first_column_caption = models.CharField(
        max_length=500,
        blank=True,
        help_text="Caption for the first image.",
        verbose_name="Image caption",
    )
    image_first_column_zoomable = models.BooleanField(
        default=False,
        verbose_name="Enable zoom for first image",
        help_text="Check this box if you want the first image to be zoomable.",
    )
    image_second_column = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Second image for three-column layouts.",
    )
    image_second_column_caption = models.CharField(
        max_length=500,
        blank=True,
        help_text="Caption for the second image.",
        verbose_name="Image caption",
    )
    image_second_column_zoomable = models.BooleanField(
        default=False,
        verbose_name="Enable zoom for second image",
        help_text="Check this box if you want the second image to be zoomable.",
    )
    body = RichTextField(blank=True)
    related_records = ParentalManyToManyField(
        "catalog.Item",
        blank=True,
        limit_choices_to={"record_status": "published", "is_public": True},
        related_name="exhibit_sections",
        help_text="Database records to list under this section.",
    )
    link_to_next_page = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    link_to_previous_page = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    link_to_subsection = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    content_panels = Page.content_panels + [
        FieldPanel("layout"),
        FieldPanel("phase"),
        FieldPanel("display_title"),
        MultiFieldPanel(
            [
                FieldPanel("image"),
                FieldPanel("image_caption"),
                FieldPanel("image_zoomable"),
            ],
            heading="Single Image",
            help_text="These fields are for the single column or two-column page layouts.",
        ),
        MultiFieldPanel(
            [
                FieldPanel("image_first_column"),
                FieldPanel("image_first_column_caption"),
                FieldPanel("image_second_column"),
                FieldPanel("image_second_column_caption"),
            ],
            heading="Three Column Image Layout",
            help_text="These fields are for the three-column page layouts.",
        ),
        FieldPanel("body"),
        FieldPanel("related_records"),
        FieldPanel("link_to_next_page"),
        FieldPanel("link_to_previous_page"),
        FieldPanel("link_to_subsection"),
        InlinePanel(
            "image_comparisons",
            label="Image Comparisons",
            help_text="The recommended page layout for displaying image comparisons are any of the two-thirds layouts or wide screen layouts.",
        ),
    ]

    def get_context(self, request, *args, **kwargs):
        from exhibits.reader import reader_for

        context = super().get_context(request, *args, **kwargs)
        context["reader"] = reader_for(self)
        return context


class ExhibitHomeGalleryImage(Orderable):
    page = ParentalKey(
        ExhibitHome, on_delete=models.CASCADE, related_name="gallery_images"
    )
    image = models.ForeignKey(
        "wagtailimages.Image", on_delete=models.CASCADE, related_name="+"
    )
    caption = models.CharField(blank=True, max_length=255)
    panels = [FieldPanel("image"), FieldPanel("caption")]


class ExhibitHomeTag(TaggedItemBase):
    content_object = ParentalKey(
        "ExhibitHome", related_name="tagged_items", on_delete=models.CASCADE
    )


class ImageComparison(Orderable):
    page = ParentalKey(
        ExhibitPage, on_delete=models.CASCADE, related_name="image_comparisons"
    )
    first_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=False,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="First image to compare",
    )
    first_image_caption = models.CharField(
        max_length=500,
        blank=True,
        help_text="Caption for the first image.",
        verbose_name="Image caption",
    )
    second_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=False,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Second image to compare",
    )
    second_image_caption = models.CharField(
        max_length=500,
        blank=True,
        help_text="Caption for the second image.",
        verbose_name="Image caption for the second image",
    )

    slider_value = models.IntegerField(default=50)

    panels = [
        FieldPanel("first_image"),
        FieldPanel("first_image_caption"),
        FieldPanel("second_image"),
        FieldPanel("second_image_caption"),
        FieldPanel("slider_value"),
    ]


@register_snippet
class HomeAboutSnippet(models.Model):
    """
    Snippet for the about text displayed on the home page
    """

    title = models.CharField(max_length=255, help_text="Title for the about section")
    subtitle = models.CharField(
        max_length=255, help_text="Subtitle for the about section", blank=True
    )
    content = RichTextField(help_text="The main content of the about section")

    panels = [
        FieldPanel("title"),
        FieldPanel("subtitle"),
        FieldPanel("content"),
    ]

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = "Home Page About Text"
        verbose_name_plural = "Home Page About Texts"
