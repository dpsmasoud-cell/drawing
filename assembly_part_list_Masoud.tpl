template 
{
    name = "template_963";
    type = GRAPHICAL;
    width = 113.5;
    maxheight = 1000;
    columns = (1, 1);
    gap = 1;
    fillpolicy = EVEN;
    filldirection = HORIZONTAL;
    margins = (0, 0, 0, 0);
    gridxspacing = 0.5;
    gridyspacing = 0.5;
    version = 3.21;
    created = "29.11.2004 12:39";
    modified = "05.02.2025 10:26";
    notes = "Converted template";

    row 
    {
        name = "ASSEMBLY";
        height = 20.5;
        visibility = TRUE;
        usecolumns = FALSE;
        rule = "if (GetValue(\"HIERARCHY_LEVEL\") == GetValue(\"CURRENT_DRAWING.ASSEMBLY.HIERARCHY_LEVEL\")) then\n  Output()\nelse\n  StepOver()\nendif";
        contenttype = "ASSEMBLY";
        sorttype = COMBINE;

        text 
        {
            name = "text_1130";
            x1 = 1.33544921875;
            y1 = 1.5;
            x2 = 1.33544921875;
            y2 = 1.5;
            string = "Mark";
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

        text 
        {
            name = "text_1133";
            x1 = 96.5;
            y1 = 1.56008446175692;
            x2 = 96.5;
            y2 = 1.56008446175692;
            string = "Length";
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 2.5;
            fontratio = 1;
            fontslant = 0;
            fontstyle = 0;
            angle = 0;
            justify = LEFT;
            pen = 0;
        };

        text 
        {
            name = "text_1134";
            x1 = 79.6080077313818;
            y1 = 1.5;
            x2 = 79.6080077313818;
            y2 = 1.5;
            string = "No.";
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

        lineorarc 
        {
            name = "lineorarc_1129";
            x1 = 0;
            y1 = 5.00008446175692;
            x2 = 112.5;
            y2 = 5;
            pen = -1;
            color = 153;
            linetype = 1;
            linewidth = 1;
            bulge = 0;
        };

        lineorarc 
        {
            name = "lineorarc_1157";
            x1 = 0;
            y1 = 8.446175691873e-005;
            x2 = 111.5;
            y2 = 0;
            pen = 0;
            color = 153;
            linetype = 1;
            linewidth = 1;
            bulge = 0;
        };

        lineorarc _tmp_833
        {
            name = "LineOrArc";
            x1 = 33.5;
            y1 = 5;
            x2 = 33.5;
            y2 = 0;
            pen = 0;
            color = 153;
            linetype = 1;
            linewidth = 1;
            bulge = 0;
        };

        lineorarc _tmp_834
        {
            name = "LineOrArc_1";
            x1 = 74;
            y1 = 5;
            x2 = 74;
            y2 = 0;
            pen = 0;
            color = 153;
            linetype = 1;
            linewidth = 1;
            bulge = 0;
        };

        lineorarc _tmp_836
        {
            name = "LineOrArc_3";
            x1 = 91;
            y1 = 5;
            x2 = 91;
            y2 = 0;
            pen = 0;
            color = 153;
            linetype = 1;
            linewidth = 1;
            bulge = 0;
        };

        row 
        {
            name = "PART";
            height = 7;
            visibility = TRUE;
            usecolumns = FALSE;
            rule = "if (GetValue(\"ASSEMBLY.HIERARCHY_LEVEL\") == GetValue(\"CURRENT_DRAWING.ASSEMBLY.HIERARCHY_LEVEL\")) then\n  Output()\nelse\n  StepOver()\nendif";
            contenttype = "PART";
            sorttype = COMBINE;

            valuefield _tmp_893
            {
                name = "MAIN_PART_field";
                location = (85.5, 2);
                formula = "GetValue(\"MAIN_PART\")";
                datatype = INTEGER;
                class = "";
                cacheable = TRUE;
                justify = LEFT;
                visibility = FALSE;
                angle = 0;
                length = 1;
                sortdirection = DESCENDING;
                fontname = "Arial Narrow";
                fontcolor = 153;
                fonttype = 2;
                fontsize = 2;
                fontratio = 1.79470717408907;
                fontstyle = 0;
                fontslant = 0;
                pen = 0;
                oncombine = NONE;
            };

            valuefield 
            {
                name = "PART_POS";
                location = (1.5, 2.06287378325462);
                formula = "GetValue(\"PART_POS\")";
                datatype = STRING;
                class = "";
                cacheable = TRUE;
                justify = LEFT;
                visibility = TRUE;
                angle = 0;
                length = 14;
                decimals = 0;
                sortdirection = ASCENDING;
                fontname = "Arial Narrow";
                fontcolor = 153;
                fonttype = 2;
                fontsize = 3.5;
                fontratio = 1;
                fontstyle = 1;
                fontslant = 0;
                pen = 0;
                oncombine = NONE;
            };

            valuefield 
            {
                name = "PROFILE";
                location = (34.5, 2.06287378325462);
                formula = "GetValue(\"PROFILE\")";
                datatype = STRING;
                class = "";
                cacheable = TRUE;
                justify = LEFT;
                visibility = TRUE;
                angle = 0;
                length = 18;
                decimals = 0;
                sortdirection = NONE;
                fontname = "Arial Narrow";
                fontcolor = 153;
                fonttype = 2;
                fontsize = 3.5;
                fontratio = 1;
                fontstyle = 1;
                fontslant = 0;
                pen = 0;
                oncombine = NONE;
            };

            valuefield 
            {
                name = "NUMBER";
                location = (79, 2.06287378325462);
                formula = "GetValue(\"NUMBER\")";
                datatype = INTEGER;
                class = "";
                cacheable = TRUE;
                justify = CENTERED;
                visibility = TRUE;
                angle = 0;
                length = 3;
                decimals = 0;
                sortdirection = NONE;
                fontname = "Arial Narrow";
                fontcolor = 153;
                fonttype = 2;
                fontsize = 3.5;
                fontratio = 1;
                fontstyle = 1;
                fontslant = 0;
                pen = 0;
                oncombine = CLOSESUM;
            };

            valuefield 
            {
                name = "LENGTH";
                location = (96, 2.06287378325462);
                formula = "GetValue(\"LENGTH\")";
                datatype = DOUBLE;
                class = "Length";
                cacheable = TRUE;
                justify = LEFT;
                visibility = TRUE;
                angle = 0;
                length = 5;
                decimals = 0;
                sortdirection = NONE;
                fontname = "Arial Narrow";
                fontcolor = 153;
                fonttype = 2;
                fontsize = 3.5;
                fontratio = 1;
                fontstyle = 1;
                fontslant = 0;
                pen = 0;
                oncombine = NONE;
                unit = "mm";
            };

            lineorarc _tmp_837
            {
                name = "LineOrArc_4";
                x1 = 91;
                y1 = 7;
                x2 = 91;
                y2 = 0;
                pen = 0;
                color = 153;
                linetype = 1;
                linewidth = 1;
                bulge = 0;
            };

            lineorarc _tmp_839
            {
                name = "LineOrArc_5";
                x1 = 33.5;
                y1 = 7;
                x2 = 33.5;
                y2 = 0;
                pen = 0;
                color = 153;
                linetype = 1;
                linewidth = 1;
                bulge = 0;
            };

            lineorarc _tmp_840
            {
                name = "LineOrArc_2";
                x1 = 74;
                y1 = 7;
                x2 = 74;
                y2 = 0;
                pen = 0;
                color = 153;
                linetype = 1;
                linewidth = 1;
                bulge = 0;
            };

            lineorarc _tmp_1
            {
                name = "LineOrArc_6";
                x1 = 0;
                y1 = 0;
                x2 = 113.5;
                y2 = 0;
                pen = -1;
                color = 159;
                linetype = 1;
                linewidth = 1;
                bulge = 0;
            };
        };

        row _tmp_842
        {
            name = "SUBASSEMBLY";
            height = 6;
            visibility = TRUE;
            usecolumns = FALSE;
            rule = "if (GetValue(\"HIERARCHY_LEVEL\") == GetValue(\"CURRENT_DRAWING.ASSEMBLY.HIERARCHY_LEVEL\")+1) then\n  Output()\nelse\n  StepOver()\nendif";
            contenttype = "ASSEMBLY";
            sorttype = COMBINE;

            valuefield _tmp_844
            {
                name = "SUBPOS";
                location = (1.5, 1.5);
                formula = "GetValue(\"ASSEMBLY_POS\")";
                datatype = STRING;
                class = "";
                cacheable = TRUE;
                justify = LEFT;
                visibility = TRUE;
                angle = 0;
                length = 12;
                decimals = 0;
                sortdirection = ASCENDING;
                fontname = "Arial Narrow";
                fontcolor = 153;
                fonttype = 2;
                fontsize = 2.5;
                fontratio = 1;
                fontstyle = 0;
                fontslant = 0;
                pen = 0;
                oncombine = NONE;
            };

            valuefield _tmp_853
            {
                name = "SUBNUM";
                location = (79.5, 2);
                formula = "GetValue(\"NUMBER\")";
                datatype = INTEGER;
                class = "";
                cacheable = TRUE;
                justify = CENTERED;
                visibility = TRUE;
                angle = 0;
                length = 3;
                decimals = 0;
                sortdirection = NONE;
                fontname = "Arial Narrow";
                fontcolor = 153;
                fonttype = 2;
                fontsize = 2.5;
                fontratio = 1;
                fontstyle = 0;
                fontslant = 0;
                pen = 0;
                oncombine = SUM;
            };

            lineorarc _tmp_864
            {
                name = "LineOrArc_18";
                x1 = 74;
                y1 = 6;
                x2 = 74;
                y2 = 0;
                pen = 0;
                color = 153;
                linetype = 1;
                linewidth = 1;
                bulge = 0;
            };

            lineorarc _tmp_866
            {
                name = "LineOrArc_20";
                x1 = 91;
                y1 = 6;
                x2 = 91;
                y2 = 0;
                pen = 0;
                color = 153;
                linetype = 1;
                linewidth = 1;
                bulge = 0;
            };

            lineorarc _tmp_870
            {
                name = "LineOrArc_21";
                x1 = 33.5;
                y1 = 6;
                x2 = 33.5;
                y2 = 0;
                pen = 0;
                color = 153;
                linetype = 1;
                linewidth = 1;
                bulge = 0;
            };

            text _tmp_832
            {
                name = "Assembly";
                x1 = 34.70654296875;
                y1 = 2;
                x2 = 34.70654296875;
                y2 = 2;
                string = "Sub Assembly";
                fontname = "Arial Narrow";
                fontcolor = 153;
                fonttype = 2;
                fontsize = 2.5;
                fontratio = 1;
                fontslant = 0;
                fontstyle = 0;
                angle = 0;
                justify = CENTERED;
                pen = -1;
            };
        };

        text _tmp_2
        {
            name = "Builder : Dej Pol Soole";
            x1 = 16;
            y1 = 15;
            x2 = 16;
            y2 = 15;
            string = "DEJ POL SOOLE";
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 3;
            fontratio = 1;
            fontslant = 0;
            fontstyle = 1;
            angle = 0;
            justify = LEFT;
            pen = -1;
        };

        text _tmp_4
        {
            name = "Text";
            x1 = 1.5;
            y1 = 7;
            x2 = 1.5;
            y2 = 7;
            string = "Project Name :";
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

        valuefield _tmp_6
        {
            name = "PROJECT.MODEL_field";
            location = (25.28125, 7);
            formula = "GetValue(\"PROJECT.MODEL\")";
            datatype = STRING;
            class = "";
            cacheable = TRUE;
            justify = LEFT;
            visibility = TRUE;
            angle = 0;
            length = 25;
            decimals = 0;
            sortdirection = NONE;
            fontname = "Malgun Gothic Semilight";
            fontcolor = 153;
            fonttype = 2;
            fontsize = 3;
            fontratio = 1;
            fontstyle = 1;
            fontslant = 0;
            pen = -1;
            oncombine = NONE;
        };

        text _tmp_8
        {
            name = "Text_1";
            x1 = 1.5;
            y1 = 15;
            x2 = 1.5;
            y2 = 15;
            string = "Builder  : ";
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

        text _tmp_1
        {
            name = "Profile";
            x1 = 35;
            y1 = 1.5;
            x2 = 35;
            y2 = 1.5;
            string = "Profile";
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

        picture _tmp_0
        {
            name = "Picture";
            file = "dejpooleee.png";
            refpoint = (85.5, 6.5);
            height = 12;
            width = 27;
        };
    };
};
