
template 
{
    name = "template_1";
    type = GRAPHICAL;
    width = 113;
    maxheight = 100;
    columns = (1, 1);
    gap = 1;
    fillpolicy = EVEN;
    filldirection = HORIZONTAL;
    margins = (0, 0, 0, 0);
    gridxspacing = 2.5;
    gridyspacing = 2.5;
    version = 3.21;
    created = "29.11.2004 12:36";
    modified = "26.04.2026 09:24";
    notes = "Converted template";

    header _tmp_0
    {
        name = "Header";
        height = 12.5;

        valuefield _tmp_2
        {
            name = "DRAWING.TITLE1_field";
            location = (2.5, 5);
            formula = "GetValue(\"DRAWING.TITLE1\")";
            datatype = STRING;
            class = "";
            cacheable = TRUE;
            justify = CENTERED;
            visibility = TRUE;
            angle = 0;
            length = 32;
            decimals = 0;
            sortdirection = NONE;
            fontname = "B Nazanin";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 3.5;
            fontratio = 1;
            fontstyle = 1;
            fontslant = 0;
            pen = -1;
            oncombine = NONE;
        };
    };

    row 
    {
        name = "ASSEMBLY";
        height = 15;
        visibility = TRUE;
        usecolumns = FALSE;
        rule = "";
        contenttype = "ASSEMBLY";
        sorttype = COMBINE;

        valuefield 
        {
            name = "MODEL_TOTAL";
            location = (85.2294921875, 10);
            formula = "GetValue(\"MODEL_TOTAL\")";
            datatype = INTEGER;
            class = "";
            cacheable = TRUE;
            justify = LEFT;
            visibility = TRUE;
            angle = 0;
            length = 10;
            decimals = 0;
            sortdirection = NONE;
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 4;
            fontratio = 1;
            fontstyle = 1;
            fontslant = 0;
            pen = 0;
            oncombine = NONE;
        };

        valuefield 
        {
            name = "ASSEMBLY_POS";
            location = (26.650390625, 2.5);
            formula = "GetValue(\"ASSEMBLY_POS\")";
            datatype = STRING;
            class = "";
            cacheable = TRUE;
            justify = LEFT;
            visibility = TRUE;
            angle = 0;
            length = 15;
            decimals = 0;
            sortdirection = NONE;
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 3.5;
            fontratio = 1;
            fontstyle = 1;
            fontslant = 0;
            pen = 0;
            oncombine = NONE;
        };

        text 
        {
            name = "text_5";
            x1 = 77.2587890625;
            y1 = 10;
            x2 = 77.2587890625;
            y2 = 10;
            string = "No :";
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 2.5;
            fontratio = 1;
            fontslant = 0;
            fontstyle = 0;
            angle = 0;
            justify = CENTERED;
            pen = 0;
        };

        valuefield _tmp_833
        {
            name = "NAME";
            location = (28.981560915709, 10);
            formula = "GetValue(\"ASSEMBLY_NAME\")";
            datatype = STRING;
            class = "";
            cacheable = TRUE;
            justify = LEFT;
            visibility = TRUE;
            angle = 0;
            length = 15;
            decimals = 0;
            sortdirection = NONE;
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 3.5;
            fontratio = 1;
            fontstyle = 1;
            fontslant = 0;
            pen = 0;
            oncombine = NONE;
        };

        text _tmp_0
        {
            name = "Name:";
            x1 = 2.5;
            y1 = 10;
            x2 = 2.5;
            y2 = 10;
            string = "Assembly Name :";
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 2.5;
            fontratio = 1;
            fontslant = 0;
            fontstyle = 0;
            angle = 0;
            justify = LEFT;
            pen = -1;
        };

        text _tmp_2
        {
            name = "Text";
            x1 = 2.5;
            y1 = 2.5;
            x2 = 2.5;
            y2 = 2.5;
            string = "Assembly Pos :";
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 2.5;
            fontratio = 1;
            fontslant = 0;
            fontstyle = 0;
            angle = 0;
            justify = LEFT;
            pen = -1;
        };

        lineorarc _tmp_3
        {
            name = "LineOrArc";
            x1 = 0;
            y1 = 15;
            x2 = 110;
            y2 = 15;
            pen = -1;
            color = 153;
            linetype = 1;
            linewidth = 1;
            bulge = 0;
        };

        lineorarc _tmp_5
        {
            name = "LineOrArc_1";
            x1 = 0;
            y1 = 0;
            x2 = 110;
            y2 = 0;
            pen = -1;
            color = 153;
            linetype = 1;
            linewidth = 1;
            bulge = 0;
        };

        text _tmp_1
        {
            name = "Text_1";
            x1 = 75;
            y1 = 2.5;
            x2 = 75;
            y2 = 2.5;
            string = "Type :";
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 2.5;
            fontratio = 1;
            fontslant = 0;
            fontstyle = 0;
            angle = 0;
            justify = CENTERED;
            pen = 0;
        };

        valuefield _tmp_3
        {
            name = "ValueField";
            location = (86.1328125, 2.5);
            formula = "GetValue(\"FABRICATION_CODE\")";
            datatype = STRING;
            class = "";
            cacheable = TRUE;
            justify = LEFT;
            visibility = TRUE;
            angle = 0;
            length = 10;
            decimals = 0;
            sortdirection = NONE;
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 4;
            fontratio = 1;
            fontstyle = 1;
            fontslant = 0;
            pen = 0;
            oncombine = NONE;
        };
    };
};
